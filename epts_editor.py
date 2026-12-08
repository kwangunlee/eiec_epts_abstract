"""단락별 대화와 적용본을 Streamlit 세션 단위로 관리한다."""
import json

import streamlit as st
from openai import OpenAI

from epts_lab_core import render_main, render_parts, revise_part


def start_editing(draft, chosen, depth):
    histories = {}
    for section in ("background", "main"):
        for i, part in enumerate(getattr(draft, section)):
            histories[f"{section}_{i}"] = {
                "applied": 0,
                "versions": [{"instruction": "최초 생성", "text": part.text, "sources": part.sources}],
            }
    st.session_state.update(draft=draft, draft_selection=tuple(chosen), draft_depth=depth,
                            histories=histories, editing=None)
    for k in list(st.session_state):
        if k.startswith("studio_edit_"):
            del st.session_state[k]


def render_editor(review, key, model, stale, attempt):
    state = st.session_state
    draft, analysis = state.draft, review.analysis
    selected = state.draft_selection
    for section, label in (("background", "정책배경"), ("main", "주요내용")):
        st.subheader(label)
        for i, part in enumerate(getattr(draft, section)):
            slot = f"{section}_{i}"
            history = state.histories[slot]
            versions = history["versions"]
            title = part.heading or f"{label} {i + 1}단락"
            with st.container(border=True):
                st.markdown(f"**{title}**")
                st.text(part.text)
                st.caption(f"적용본 v{history['applied'] + 1} · 근거 " +
                           ", ".join(f"F{n} (PDF {analysis.items[n-1].page}쪽)" for n in part.sources))
                if st.button("다시 작성" if state.editing != slot else "대화 닫기", key=f"studio_edit_open_{slot}"):
                    state.editing = None if state.editing == slot else slot
                    st.rerun()
                if state.editing != slot:
                    continue
                prefix = f"studio_edit_{slot}_{len(versions)}"
                base = st.selectbox("이어서 쓸 버전", range(len(versions)), index=len(versions)-1,
                                    format_func=lambda j, entries=versions: f"v{j+1} · {entries[j]['instruction'][:55]}",
                                    key=f"{prefix}_base")
                viewed = versions[base]
                st.text(viewed["text"])
                with st.expander("이 버전의 원문 근거"):
                    for n in viewed["sources"]:
                        item = analysis.items[n-1]
                        st.write(f"F{n} · PDF {item.page}쪽 · {item.passage}")
                original = versions[0]["sources"]
                # 게시 위치는 최초 생성 당시 항목이 결정한다. 수정본의 인용 순서와 독립적이다.
                path = analysis.items[original[0]-1].path[:state.draft_depth]
                eligible = list(selected) if section == "background" else [
                    n for n in selected if analysis.items[n-1].section == "주요내용"
                    and analysis.items[n-1].path[:state.draft_depth] == path
                ]
                with st.form(f"{prefix}_prompt", clear_on_submit=False):
                    request = st.text_area("추가 지시", placeholder="첫 문장은 살리고, 이번에 발표한 조치를 앞에 배치해줘.")
                    generate = st.form_submit_button("새 버전 생성", disabled=stale or not key)
                if not key:
                    st.caption("API 키를 설정하면 추가 지시로 새 버전을 생성할 수 있습니다.")
                if generate and request.strip():
                    context = {"구역": label, "단락": i + 1, "소제목": title,
                               "정책배경": render_parts(draft.background),
                               "주요내용": render_main(draft.main, analysis, state.draft_depth)}
                    with st.spinner("이 단락을 다시 작성하고 있습니다."):
                        result = attempt(lambda: revise_part(OpenAI(api_key=key), model, analysis, eligible,
                                                             context, versions, base, request.strip()))
                    if result:
                        versions.append({"instruction": request.strip(), "base": base + 1,
                                         "text": result.text, "sources": result.sources})
                        st.rerun()
                elif generate:
                    st.info("이 단락에 반영할 지시를 입력하세요.")
                if st.button(f"v{base+1} 적용", key=f"{prefix}_apply", disabled=stale or base == history["applied"]):
                    part.text, part.sources = viewed["text"], list(viewed["sources"])
                    history["applied"] = base
                    st.rerun()
                with st.expander("직접 수정"):
                    with st.form(f"{prefix}_{base}_manual"):
                        edited = st.text_area("단락 내용", value=viewed["text"])
                        manual = st.form_submit_button("직접 수정본 저장", disabled=stale)
                    if manual and edited.strip() and edited.strip() != viewed["text"].strip():
                        versions.append({"instruction": "직접 수정", "base": base + 1,
                                         "text": edited.strip(), "sources": list(viewed["sources"])})
                        st.rerun()
    txt = f"{analysis.title}\n\n[정책배경]\n{render_parts(draft.background)}\n\n[주요내용]\n{render_main(draft.main, analysis, state.draft_depth)}\n"
    st.download_button("적용본 TXT 저장", txt, file_name="EPTS_편집본.txt", mime="text/plain",
                       disabled=stale, on_click="ignore")
    record = {"document": analysis.title, "review": review.model_dump(), "source_document": state.doc_id[1:],
              "initial_extraction": state.initial.model_dump() if "initial" in state else None,
              "selected": list(selected), "heading_depth": state.draft_depth, "draft": draft.model_dump(),
              "versions": state.histories}
    st.download_button("추출·편집 기록 JSON 저장", json.dumps(record, ensure_ascii=False, indent=2),
                       file_name="EPTS_편집기록.json", mime="application/json", on_click="ignore")
