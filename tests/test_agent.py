import json
from pathlib import Path

from langchain_core.language_models.fake_chat_models import FakeListChatModel

from t2s.agent import build_react_agent
from t2s.config import Settings
from t2s.tools import create_tools


class BindableFakeChatModel(FakeListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def test_react_agent_builds_with_schema_and_sql_tools():
    settings = Settings(Path("data/chinook.sqlite"), "fake", "v1", None, 1000, 5)
    agent = build_react_agent(BindableFakeChatModel(responses=["{}"]), settings)

    assert {"agent", "tools"}.issubset(agent.get_graph().nodes)


def test_schema_tools_list_describe_and_return_execution_errors_as_text():
    settings = Settings(Path("data/chinook.sqlite"), "fake", "v1", None, 1000, 5)
    tools = {item.name: item for item in create_tools(settings)}

    tables = json.loads(tools["lister_tables"].invoke({}))
    columns = json.loads(tools["describe_table"].invoke({"name": "Artist"}))
    error = tools["executer_sql"].invoke({"query": "DROP TABLE Artist"})

    assert "Artist" in tables
    assert any(column["name"] == "Name" and column["type"] for column in columns)
    assert error.startswith("Query error:")
