from workflow.task_provider import JiraApiTaskProvider


class FakeJira(JiraApiTaskProvider):
    FLOW = {"할 일": {"11": "진행 중"}, "진행 중": {"21": "종료 요청", "61": "할 일"}, "종료 요청": {}}

    def __init__(self, status):
        self.status = status
        self.calls = []
        self.last_error = ""

    def _request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path.endswith("?fields=status"):
            return {"fields": {"status": {"name": self.status}}}
        if path.endswith("/transitions") and method == "GET":
            return {"transitions": [{"id": k, "name": "To " + v} for k, v in self.FLOW[self.status].items()]}
        if path.endswith("/transitions") and method == "POST":
            self.status = self.FLOW[self.status][body["transition"]["id"]]
            return {}
        if path.endswith("/comment"):
            return {"id": "1"}
        return {}


def test_todo_goes_through_progress_to_done():
    j = FakeJira("할 일")
    assert j.complete_issue("APPL-1", "마스터지그 제작 완료")
    assert j.status == "종료 요청"


def test_in_progress_completes_directly():
    j = FakeJira("진행 중")
    assert j.complete_issue("APPL-2")
    assert j.status == "종료 요청"
    assert [b["transition"]["id"] for m, p, b in j.calls if m == "POST" and p.endswith("/transitions")] == ["21"]


def test_already_closed_is_ok():
    j = FakeJira("종료 요청")
    assert j.complete_issue("APPL-3")


class FakeEpic(FakeJira):
    FLOW = {"할 일": {"31": "완료", "41": "진행 중", "51": "등록", "71": "진행 중"}, "진행 중": {"31": "완료"}, "완료": {}}

    def _request(self, method, path, body=None):
        if path.endswith("/transitions") and method == "GET":
            names = {"31": "완료", "41": "진행 중", "51": "등록", "71": "To 진행"}
            return {"transitions": [{"id": k, "name": names[k]} for k in self.FLOW[self.status]]}
        return super()._request(method, path, body)


def test_epic_uses_named_transitions():
    j = FakeEpic("할 일")
    assert j.complete_issue("APPL-1036"), j.last_error
    assert j.status == "완료"


def test_delete_issue_validates_and_calls_delete():
    j = FakeJira("할 일")
    assert not j.delete_issue("bad key")
    assert j.delete_issue("APPL-1062", delete_subtasks=True)
    assert j.calls[-1][0] == "DELETE" and j.calls[-1][1].endswith("/issue/APPL-1062?deleteSubtasks=true")
