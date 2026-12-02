import json

import pytest

openai = pytest.importorskip("openai")
import httpx
from investigator.openai_analysis import openai_analyzer


@pytest.mark.parametrize("refused", [False, True])
def test_structured_analysis_through_sdk(refused):
    def respond(request):
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["max_output_tokens"] == 800
        assert body["text"]["format"]["type"] == "json_schema"
        assert body["input"] == '{"rule_id":"button-name"}'
        content = (
            {"type": "refusal", "refusal": "Declined"} if refused else
            {"type": "output_text", "annotations": [], "text": json.dumps({
                "root_cause": "Missing name", "suggested_fix": "Add descriptive text"
            })}
        )
        return httpx.Response(200, json={
            "id": "resp_test",
            "object": "response",
            "created_at": 0,
            "status": "completed",
            "model": "test-model",
            "output": [{"id": "msg_test", "type": "message", "role": "assistant",
                        "status": "completed", "content": [content]}],
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        client = openai.OpenAI(api_key="test-key", http_client=transport)
        analyze = openai_analyzer(model="test-model", client=client)
        evidence = '{"rule_id":"button-name"}'
        if refused:
            with pytest.raises(ValueError, match="no structured"):
                analyze(evidence)
        else:
            assert analyze(evidence).root_cause == "Missing name"
