from t2s import chains


def test_create_model_uses_groq_chat_client(monkeypatch):
    captured: dict[str, object] = {}

    class FakeChatGroq:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(chains, "ChatGroq", FakeChatGroq)

    chains.create_model("test-groq-model")

    assert captured["model"] == "test-groq-model"
    assert captured["temperature"] == 0
    assert captured["max_retries"] == 1
