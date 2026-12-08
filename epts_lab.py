"""로컬 EPTS 초록 작성 실험실. python -m streamlit run epts_lab.py"""
import hashlib
import json
import os
from pathlib import Path

import fitz
import streamlit as st
from epts_editor import render_editor, start_editing
from openai import APIError, AuthenticationError, OpenAI
from streamlit.errors import StreamlitSecretNotFoundError

from epts_lab_core import (
    POST, SOURCE, STUDIO_MODEL, EditorialReview, analyze, example, example_draft, example_review,
    policy_graph, review_analysis, write_draft,
)

sample_dir = Path(__file__).resolve().parent / "EPTS 실자료 비교" / "83147"
saved_review = sample_dir / "편집실 검증.json"


def configured_key():
    if key := os.getenv("OPENAI_API_KEY"):
        return key
    try:
        return st.secrets.get("OPENAI_API_KEY", "")
    except (FileNotFoundError, StreamlitSecretNotFoundError):
        return ""


def attempt(action):
    try:
        return action()
    except AuthenticationError:
        st.error("API 키 인증에 실패했습니다. 사이드바에서 키를 확인해 주세요.")
    except APIError as exc:
        code = getattr(exc, "status_code", None)
        st.error(f"OpenAI 요청에 실패했습니다 ({code or '연결 오류'}). 연결과 모델 사용 권한을 확인한 뒤 다시 시도해 주세요.")
    except ValueError as exc:
        st.error(str(exc))
    return None


def render_studio():
    st.markdown("""<style>
    .stApp {background-color:#f5f7f8;color:#182d36}
    [data-testid="stSidebar"] {background-color:#eaf0f1}
    [data-testid="stMainBlockContainer"] {max-width:1440px;padding-top:2.5rem}
    [data-testid="stVerticalBlockBorderWrapper"] {background:white;border-radius:12px}
    h1,h2,h3 {color:#143c43;letter-spacing:-.035em}
    </style>""", unsafe_allow_html=True)

    with st.sidebar:
        st.header("편집실 설정")
        writing_model = st.selectbox("작성·재작성 모델", [STUDIO_MODEL, "gpt-4.1"], key="studio_writing_model")
        modes = ["실자료 검증본", "작성 예시", "내 PDF"] if saved_review.is_file() else ["작성 예시", "내 PDF"]
        mode = st.radio("입력 방식", modes)
        demo = mode == "작성 예시"
        saved = mode == "실자료 검증본"
        if demo or saved:
            st.write("**공장·창고 화재안전 실태조사 추진계획**")
            st.caption("관계부처 합동 · 2026년 6월 12일")
            st.link_button("원문 PDF 보기", SOURCE)
            st.link_button("EPTS 게시물 보기", POST)
            if saved:
                st.info("등록된 5쪽 PDF의 재검증 결과입니다. 구조 열람에는 API 호출이 없습니다.")
                doc_id = ("review-v3", "EPTS-83147")
                key = configured_key() or st.text_input("초록 작성용 OpenAI API 키", type="password", key="session_api_key")
            else:
                st.info("원문 발췌로 만든 구조·관계 예시입니다. API 호출 없이 확인할 수 있습니다.")
                doc_id = ("review-v3", "example")
                key = configured_key() or st.text_input("재작성용 OpenAI API 키", type="password", key="session_api_key")
        else:
            uploaded = st.file_uploader("정책문서", type=["pdf"])
            focus = st.text_input("대상 안건 (선택)", placeholder="여러 안건 중 하나만 분석할 때 입력")
            key = configured_key()
            if not key:
                key = st.text_input("OpenAI API 키", type="password", key="session_api_key")
            st.caption("추출과 재검증에서 PDF를 각각 한 번 OpenAI에 전송합니다. 초록 작성에는 선택한 검증 근거를 사용합니다.")
            pdf = uploaded.getvalue() if uploaded else b""
            doc_id = ("review-v3", hashlib.sha256(pdf).hexdigest(), focus.strip(), uploaded.name if uploaded else "")

    st.title("EPTS 편집실")
    st.write("정책문서의 구조와 근거를 확인하고, 게시용 정책배경과 주요내용을 작성합니다.")

    if st.session_state.get("doc_id") != doc_id:
        for name in list(st.session_state):
            if name in {"analysis", "initial", "review", "draft", "draft_selection", "background_text", "main_text", "preview_page", "export_txt", "inspect_path", "histories", "editing", "draft_depth", "studio_depth"} or name.startswith("include_"):
                del st.session_state[name]
        st.session_state.doc_id = doc_id
        if saved:
            st.session_state.review = EditorialReview.model_validate_json(saved_review.read_bytes())
        elif demo:
            sample = example()
            st.session_state.initial = sample
            st.session_state.review = example_review(sample)
            verified = st.session_state.review.analysis
            chosen = list(range(1, len(verified.items) + 1))
            start_editing(example_draft(verified, chosen), chosen, None)

    if mode == "내 PDF":
        if not uploaded:
            st.info("왼쪽에서 분석할 정책문서 PDF를 선택하세요.")
            st.stop()
        if len(pdf) > 49_000_000:
            st.error("49 MB 이하의 PDF를 선택해 주세요.")
            st.stop()
        try:
            with fitz.open(stream=pdf, filetype="pdf") as document:
                pages = len(document)
                if not pages or document.needs_pass:
                    raise ValueError()
        except (RuntimeError, ValueError):
            st.error("읽을 수 없는 PDF입니다. 열리는지 또는 암호가 설정되어 있는지 확인해 주세요.")
            st.stop()
        st.caption(f"{uploaded.name} · PDF {pages}쪽")
        if "review" not in st.session_state:
            extracted = "initial" in st.session_state
            label = "원문 재검증 다시 시도" if extracted else "문서 구조 추출 및 원문 재검증"
            if extracted:
                st.info("1차 추출 결과를 보관했습니다. 원문 재검증부터 이어서 진행할 수 있습니다.")
            if st.button(label, type="primary", disabled=not key):
                client = OpenAI(api_key=key)
                if not extracted:
                    with st.spinner("1차 · 원문 구조와 근거를 추출하고 있습니다."):
                        result = attempt(lambda: analyze(client, uploaded.name, pdf, pages, focus))
                    if result is None:
                        st.stop()
                    st.session_state.initial = result
                with st.spinner("2차 · PDF 원문과 대조해 계층과 근거를 보완하고 있습니다."):
                    review = attempt(lambda: review_analysis(client, uploaded.name, pdf, pages, focus, st.session_state.initial))
                if review is not None:
                    st.session_state.review = review
                    st.rerun()
                st.info("1차 추출 결과는 보관되어 있습니다. 버튼을 다시 누르면 원문 재검증만 진행합니다.")
            if not key:
                st.info("사이드바에 API 키를 입력하면 분석을 시작할 수 있습니다.")
            st.stop()

    review = st.session_state.review
    analysis = review.analysis
    st.subheader(analysis.title)
    structure_tab, draft_tab = st.tabs(["문서 구조·정책 관계", "초록 작성"])
    with structure_tab:
        if isinstance(review, EditorialReview):
            st.markdown("### 이번 발표")
            st.write(review.announcement)
            st.caption("근거 " + ", ".join(f"F{n}" for n in review.announcement_sources))
            with st.expander("정책행위별 대상·조건·상태"):
                for action in review.actions:
                    st.markdown(f"**{action.action}**")
                    st.write(" · ".join(x for x in [action.actor, action.target, action.conditions, action.status] if x))
                    st.caption("근거 " + ", ".join(f"F{n}" for n in action.sources))
        graph = policy_graph(review, doc_id[1])
        st.markdown("### 원문 계층")
        branches = [n for n in graph["nodes"] if n["type"] == "원문항목"]
        tree = "\n".join("    " * (len(n["path"]) - 1) + f"└ {n['label']}   · PDF {n['page']}쪽" for n in branches)
        st.text(tree)
        options = [(), *(n["path"] for n in branches)]
        selected_path = st.selectbox("살펴볼 원문 항목", options,
                                     format_func=lambda path: " › ".join(path) or "전체 문서", key="inspect_path")
        selected_ids = set()
        for i, item in enumerate(analysis.items, 1):
            if tuple(item.path[:len(selected_path)]) == selected_path:
                selected_ids.add(i)
                st.write(f"**F{i} · {item.role}**　{item.fact}")
                st.caption(f"{' › '.join(item.path)} · PDF {item.page}쪽 · {item.passage}")
        if not selected_ids:
            st.caption("이 항목에 연결된 사실이 없습니다.")
        st.markdown("#### 원문에서 추출한 정책 관계")
        st.caption("모델이 제안한 관계입니다. 연결 방향과 근거 구절을 함께 확인하세요.")
        links = [link for link in review.links if link.source in selected_ids or link.target in selected_ids]
        for link in links:
            start, end = analysis.items[link.source - 1], analysis.items[link.target - 1]
            st.write(f"**F{link.source} {start.role} → {link.relation} → F{link.target} {end.role}**")
            st.write(f"{start.fact} → {end.fact}")
            st.caption(f"PDF {link.page}쪽 · {link.passage}")
        if not links:
            st.caption("이 항목에 대해 추출된 정책 간 관계가 없습니다.")
        st.download_button("구조와 관계 JSON 저장", json.dumps(graph, ensure_ascii=False, indent=2),
                           file_name="epts_policy_graph.json", mime="application/json", on_click="ignore")

    with structure_tab.expander("원문 대조 및 보완 내역" + (" · 예시" if demo else "")):
        if "initial" in st.session_state:
            before, after = st.columns(2)
            for col, label, version in [(before, "1차 추출", st.session_state.initial), (after, "원문 대조 후", analysis)]:
                paths = ([" › ".join(h.path) for h in review.outline] if version is analysis else
                         list(dict.fromkeys(" › ".join(item.path) for item in version.items)))
                col.markdown(f"**{label}** · 경로 {len(paths)}개 · 근거 {len(version.items)}건")
                col.text("\n".join(paths))
        for note in review.corrections:
            st.write("• " + note)
        if not review.corrections:
            st.caption("재검증에서 보고된 보완 사항이 없습니다.")
        for note in review.unresolved:
            st.warning("원문 확인 필요 · " + note)
    left, right = draft_tab.columns([1, 1.12], gap="large")
    with left:
        st.markdown("### 원문 구조와 근거")
        st.caption("초록에 반영할 근거를 선택하세요. 쪽수는 표지를 포함한 PDF 순서입니다.")
        chosen = []
        for i, item in enumerate(analysis.items, 1):
            with st.container(border=True):
                checked = st.checkbox(f"{i}. {' › '.join(item.path)}", key=f"include_{i}", value=True)
                if checked:
                    chosen.append(i)
                st.caption(f"PDF {item.page}쪽  ·  {item.section}  ·  {item.role}")
                st.write(item.fact)
                with st.expander("원문 구절"):
                    st.text(item.passage)
                    if demo:
                        st.link_button(f"PDF {item.page}쪽 보기", f"{SOURCE}#page={item.page}")
        if mode == "내 PDF" or saved:
            with structure_tab.expander("PDF 페이지 대조"):
                if saved:
                    pdf = (sample_dir / "R26060579-2.pdf").read_bytes()
                    with fitz.open(stream=pdf, filetype="pdf") as document:
                        pages = len(document)
                page = st.number_input("확인할 PDF 쪽", min_value=1, max_value=pages, key="preview_page")
                if st.button("선택한 페이지 표시"):
                    with fitz.open(stream=pdf, filetype="pdf") as document:
                        sheet = document[page - 1]
                        scale = min(1.4, 1400 / max(sheet.rect.width, sheet.rect.height, 1))
                        st.image(sheet.get_pixmap(matrix=fitz.Matrix(scale, scale)).tobytes("png"))

    with right:
        st.markdown("### 게시용 초록")
        depth = st.selectbox("주요내용의 소제목 깊이", [1, 2, None], format_func=lambda d: f"상위 {d}단계" if d else "원문 전체 계층", key="studio_depth") if not demo else None
        sections = {analysis.items[i - 1].section for i in chosen}
        st.caption(f"근거 {len(chosen)}건 선택 · " + ("발췌 예시 조합" if demo else writing_model))
        if "주요내용" not in sections:
            st.info("주요내용에 담을 근거를 한 건 이상 선택하세요.")
        if st.button("선택한 근거로 초록 작성", type="primary",
                     disabled="주요내용" not in sections or (not demo and not key)):
            with st.spinner("선택한 근거를 게시 형식으로 정리하고 있습니다."):
                draft = attempt(lambda: example_draft(analysis, chosen) if demo else
                                write_draft(OpenAI(api_key=key), analysis, chosen, depth, writing_model))
            if draft:
                start_editing(draft, chosen, depth)

        if "draft" in st.session_state:
            stale = st.session_state.draft_selection != tuple(chosen) or depth != st.session_state.draft_depth
            if stale:
                st.warning("근거 선택 또는 소제목 깊이가 바뀌었습니다. 새 선택을 반영하려면 초록을 다시 작성하세요.")
            render_editor(review, key, writing_model, stale, attempt)
        else:
            st.info("왼쪽에서 원문 근거를 확인한 뒤 초록을 작성하세요.")


if __name__ == "__main__":
    st.set_page_config(page_title="EPTS 편집실", page_icon="📑", layout="wide")
    render_studio()
