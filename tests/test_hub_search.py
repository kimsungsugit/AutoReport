from scripts import hub_chat, hub_search

ROWS = [
    ("commit", "AutoReport@abc123", "허브 챗과 그룹웨어 연결 APPL-1", "AutoReport", "2026-12-11", ""),
    ("mail", "m1", "[협조요청]2026 전산 자산 조사 협조 요청의 건", "총무팀 비밀 미리보기 내용", "2026-12-10", ""),
    ("jira", "APPL-984", "APPL-984 사용자 매뉴얼 개정", "할 일 CyberSecurity", "2026-11-30", "http://jira/APPL-984"),
    ("doc", "d1", "사용자 매뉴얼 개정 초안", "# 사용자 매뉴얼 개정\nBLF 파일 읽기", "2026-12-11", "/hub/doc/d1"),
]


def test_search_korean_partial_and_short_words(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_search, "INDEX_DB", tmp_path / "index.sqlite")
    assert hub_search.rebuild(ROWS) == 4
    res = hub_search.search("자산 조사", build=False)["results"]
    assert [r["ref"] for r in res] == ["m1"] and "snippet" in res[0]
    assert {r["ref"] for r in hub_search.search("매뉴얼", build=False)["results"]} == {"APPL-984", "d1"}
    assert [r["ref"] for r in hub_search.search("챗", build=False)["results"]] == ["AutoReport@abc123"]  # 한 글자는 LIKE
    only_docs = hub_search.search("매뉴얼", sources=["doc"], build=False)["results"]
    assert [r["source"] for r in only_docs] == ["doc"]
    llm = hub_search.search("자산 조사", for_llm=True, build=False)["results"]
    assert "snippet" not in llm[0]  # 메일 미리보기는 Gemini 로 보내지 않는다


def test_chat_search_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_search, "INDEX_DB", tmp_path / "index.sqlite")
    hub_search.rebuild(ROWS)
    monkeypatch.setattr(hub_search, "ensure", lambda force=False: None)
    text = hub_chat.rule_reply("자산 조사 메일 찾아줘")["text"]
    assert "자산 조사" in text and "[메일]" in text and "(메일)" in text
    text = hub_chat.rule_reply("검색 매뉴얼")["text"]
    assert "[Jira] APPL-984" in text and "/hub/doc/d1" in text


def test_chat_content_question_and_files(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_search, "INDEX_DB", tmp_path / "index.sqlite")
    rows = ROWS + [("doc", "m1", "회의록 2026-12-14 주간 회의", "## 결정 사항\n- 납기는 1월 15일로 한다", "2026-12-14", "/hub/doc/m1"),
                   ("file", "f1", "견적서_그린코어.xlsx", "Documents D:/Docs/견적서_그린코어.xlsx", "2026-12-01", ""),
                   ("gw", "g1", "[연차]R&D본부_김성수_261222", "그룹웨어 내 결재 종결", "2026-12-08", "")]
    hub_search.rebuild(rows)
    monkeypatch.setattr(hub_search, "ensure", lambda force=False: None)
    text = hub_chat.rule_reply("지난주 회의에서 납기 뭐라고 했어?")["text"]
    assert "회의록 2026-12-14 주간 회의" in text and "1월 15일" in text and "Claude" in text
    assert "견적서_그린코어.xlsx" in hub_chat.rule_reply("파일 견적서 찾아줘")["text"]
    assert "R&D본부" in hub_chat.rule_reply("결재 연차 찾아줘")["text"]
    for_llm = hub_search.search("납기", 5, ["doc"], for_llm=True)["results"]
    assert for_llm and "snippet" not in for_llm[0]
