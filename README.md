# Secure Chinook Text-to-SQL — technical guide

This README is the code-first guide to the whole repository. It explains how modules call one another, what important statements do, where to look when changing behavior, and how to debug failures. The local docs/ folder contains optional private study chapters; it is intentionally ignored by Git, so this README keeps the complete technical reference for a GitHub clone.

Line references below point at the current files. If you edit a file, line numbers can shift; function names and paths are the stable landmarks.

## 1. What the program does

A user submits a business question. The app discovers its database tools from a local MCP server, reads the schema, asks a model to write a SQLite SELECT query, validates the query, executes it with read-only limits, and asks the model to phrase the returned data.

~~~mermaid
sequenceDiagram
    actor User
    participant API as FastAPI api.py
    participant Graph as LangGraph graph.py
    participant Chain as LCEL chains.py
    participant MCP as MCP server mcp_server.py
    participant DB as SQLite security.py
    User->>API: POST /ask + question + API key
    API->>Graph: arun_graph(question)
    Graph->>MCP: get_database_schema()
    MCP->>DB: get_schema(database_path)
    DB-->>MCP: schema description
    MCP-->>Graph: schema description
    Graph->>Chain: generation chain(question, schema)
    Chain-->>Graph: SQLOutput(sql, explanation)
    Graph->>DB: validate_sql(sql)
    DB-->>Graph: bounded SELECT or validation error
    Graph->>MCP: executer_sql(bounded SELECT)
    MCP->>DB: execute_sql(bounded SELECT)
    DB-->>MCP: bounded rows or execution error
    MCP-->>Graph: JSON rows or execution error
    opt First execution error
      Graph->>Chain: fix chain(question, schema, SQL, exact error)
      Chain-->>Graph: corrected SQLOutput
      Graph->>DB: validate corrected SQL
      Graph->>MCP: execute corrected SQL
    end
    Graph->>Chain: answer chain(question, explanation, rows)
    Chain-->>Graph: plain-language answer
    Graph-->>API: answer, SQL, rows, attempts
    API-->>User: JSON response
~~~

The diagram summarizes the successful path and one possible repair. The actual routing is implemented by the nodes and conditional edges in **src/t2s/graph.py**.

## 2. Repository map

| Path | Job |
|---|---|
| **src/t2s/config.py** | Environment variables and default limits |
| **src/t2s/schemas.py** | Pydantic request, response, and generated SQL models |
| **src/t2s/prompts.py** | System rules, prompt v1/v2, repair prompt, answer prompt |
| **src/t2s/chains.py** | Model creation and LCEL prompt/model/parser pipelines |
| **src/t2s/security.py** | Schema introspection, SQL AST checks, read-only SQLite execution |
| **src/t2s/graph.py** | Fixed LangGraph workflow and retry routing |
| **src/t2s/tools.py** | MCP stdio client configuration plus legacy local tool wrappers for deterministic checks |
| **src/t2s/mcp_server.py** | MCP server exposing schema, table, and read-only SQL tools |
| **src/t2s/agent.py** | ReAct-style LangGraph agent that discovers tools from the MCP server |
| **src/t2s/api.py** | FastAPI routes and request checks |
| **src/t2s/evaluators.py** | Execution accuracy, valid SQL, safety, latency, token metrics |
| **src/t2s/evaluation.py** | Local benchmark loading/scoring and dataset upload helper |
| **evals/run_experiments.py** | LangSmith dataset setup, four model/prompt experiments, CSV reports |
| **data/chinook.sqlite** | The SQLite database |
| **data/eval/questions.jsonl** | 20 question/reference-SQL records |
| **data/eval/security.jsonl** | Five dangerous user requests |
| **tests/** | Deterministic behavior, security, API, and evaluator tests |
| **pyproject.toml** | Install metadata, dependencies, pytest and Ruff settings |
| **Dockerfile** | Container image and non-root runtime |
| **frontend/** | React and Vite user interface for asking the database questions |
| **.github/workflows/ci.yml** | Lint and test steps on pushes/pull requests |
| **requirements.txt** | Alternative flat dependency list; pyproject.toml is the package/install source of truth |
| **.env.example** | Names the environment variables expected for a local Groq run |
| **.gitignore** | Prevents local secrets, caches, and generated reports from being committed |
| **.dockerignore** | Keeps tests, caches, and local environment files out of the image |

**src/t2s/__init__.py:1** is the package docstring; it executes no application logic. The Python package is under **src/t2s**. This is the standard “src layout”: Python imports the installed package as **t2s**, while test configuration adds **src** to the import path.

## 3. Install and run

Use Python 3.11 or newer.

~~~bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
test -f .env || cp .env.example .env
~~~

Edit **.env** and set your Groq API key as **GROQ_API_KEY**, a supported Groq model as **MODEL_NAME**, and a private **API_KEY** for authenticating requests to this app. Then start the server:

The local limits can be tuned in the same file: **MAX_QUESTION_CHARS** limits question size, **REQUEST_TIMEOUT_SECONDS** limits the full agent request, **QUERY_TIMEOUT_SECONDS** limits SQLite execution, **MAX_ROWS** caps database results, and **MAX_ROWS_FOR_ANSWER** caps the rows sent to the answer model. The answer-row cap must not exceed the database-row cap.

~~~bash
uvicorn t2s.api:app --reload
~~~

Example request:

~~~bash
API_KEY="$(python -c 'from dotenv import dotenv_values; print(dotenv_values(".env")["API_KEY"])')"
curl -X POST http://127.0.0.1:8000/ask \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: ${API_KEY}" \
  -d '{"question":"How many customers are from Brazil?"}'
unset API_KEY
~~~

## 3.1 Langfuse observability

The app uses Langfuse's LangChain callback integration to trace the LangGraph run and its prompt/model chains. Tracing is optional: if either Langfuse key is blank, the app runs normally and does not create a callback. When both keys are present, graph steps, model inputs and outputs, timing, and available token usage are sent to the configured Langfuse project.

1. Create or open a Langfuse project and copy its **Public key** and **Secret key** from project settings.
2. Add them to your private root **.env** file:

~~~dotenv
LANGFUSE_PUBLIC_KEY=pk-lf-your-project-public-key
LANGFUSE_SECRET_KEY=sk-lf-your-project-secret-key
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_TRACING_ENVIRONMENT=development
~~~

Use the base URL for your Langfuse region. For example, EU Cloud uses **https://cloud.langfuse.com** and US Cloud uses **https://us.cloud.langfuse.com**. Self-hosted deployments should use their own Langfuse URL. Keep the secret key private; `.env` is ignored by Git.

3. Install the updated project dependencies and restart the API:

~~~bash
pip install -e '.[dev]'
uvicorn t2s.api:app --reload
~~~

Ask a question through the API or React UI, then open the Langfuse project's trace view. The trace includes model prompts and outputs, which can include the user question, database schema, generated SQL, and returned rows. Those values are sent to Langfuse as well as the model provider. Do not enable remote tracing for data you are not allowed to send to that Langfuse project.

If traces do not appear, check that both keys belong to the same project, the base URL matches your region, and the API process was restarted after editing **.env**. Tracing uses the official `langfuse.langchain.CallbackHandler` for LangChain 1.x and LangGraph runs.

## 3.2 React interface

The React UI lives in **frontend/**. It sends the same authenticated **POST /ask** request shown above and displays the natural-language answer, generated SQL, returned rows, latency, and attempt count. Its API key field accepts the private app **API_KEY** from **.env**; it is not the Groq **GROQ_API_KEY**. The value stays in browser memory and is cleared when the page is refreshed or closed.

To run the interface during development, use two terminals from the repository root. Start the API in the first terminal:

~~~bash
uvicorn t2s.api:app --reload
~~~

In the second terminal, use Node.js 22.12 or newer and run:

~~~bash
cd frontend
npm ci
npm run dev
~~~

Open the local URL printed by Vite (normally **http://127.0.0.1:5173**). Vite proxies **/ask** and **/health** to the FastAPI server on port 8000, so the browser and API can communicate during development without adding cross-origin settings. Enter the app API key from **.env** using the **Add API key** button.

To build the frontend for same-origin serving by FastAPI:

~~~bash
cd frontend
npm ci
npm run build
cd ..
uvicorn t2s.api:app --reload
~~~

After the build, FastAPI serves the interface at **http://127.0.0.1:8000/** while keeping the existing API routes. The Dockerfile also builds the React assets in a Node build stage and copies them into the Python image.

Run the local checks:

~~~bash
ruff check src tests evals
pytest -q
~~~

Run paid LangSmith experiments only after configuring **LANGSMITH_API_KEY**, **GROQ_API_KEY**, **MODEL_NAME**, and **MODEL_NAME_B**:

~~~bash
python -m evals.run_experiments
~~~

This command calls model APIs, creates or reuses LangSmith datasets, and writes CSV files below **docs/results/**. Do not run it accidentally if model API usage is not acceptable.

## 4. One request, traced through the implementation

Question: “How many customers are from Brazil?”

1. **HTTP parsing.** FastAPI receives JSON and Pydantic validates/normalizes the question in **src/t2s/schemas.py:20–29**.
2. **Authentication and size.** **src/t2s/api.py:39–52** checks API key configuration, compares the header, and rejects too many question characters.
3. **Graph execution.** **src/t2s/api.py:54–64** applies the request deadline and awaits **arun_graph**.
4. **MCP discovery.** **src/t2s/graph.py:arun_graph** creates a `MultiServerMCPClient`, launches **t2s.mcp_server** over stdio, and discovers its published tools.
5. **Schema injection.** The graph calls the server's **get_database_schema** tool. The server delegates the read to **security.py**, then the graph builds generation, correction, and answer chains with that schema.
6. **SQL generation.** **src/t2s/graph.py:67–88** invokes the generation chain. The model may return something like:

   ~~~json
   {"sql":"SELECT COUNT(*) AS n FROM Customer WHERE Country = 'Brazil'","explanation":"Counts Brazilian customers."}
   ~~~

7. **Structured parsing.** **src/t2s/chains.py:24–38** connects prompt, model, and Pydantic parser. The parsed output is an **SQLOutput**.
8. **Validation.** **src/t2s/graph.py:90–95** calls **validate_sql**. **src/t2s/security.py:38–96** parses SQLite SQL, rejects disallowed forms, and wraps the safe SELECT in an outer LIMIT.
9. **Read-only execution.** **src/t2s/graph.py** calls the MCP **executer_sql** tool. **src/t2s/mcp_server.py** delegates to **security.py:execute_sql**, which opens SQLite read-only and applies timeout and row caps.
10. **Answer generation.** **src/t2s/graph.py:139–151** serializes a small number of result rows and calls the answer chain.
11. **Response.** **src/t2s/api.py:66–85** checks response types and returns answer, SQL, rows, attempt count, and measured latency.

If step 8 refuses the query, the graph goes to **refuse** and SQLite is never called. If step 9 errors, the graph may try one correction cycle.

### MCP server and client boundary

The MCP server is **src/t2s/mcp_server.py**. It publishes four tools: **lister_tables**, **describe_table**, **get_database_schema**, and **executer_sql**. The server does not contain a second SQL safety implementation: it delegates to the existing functions in **src/t2s/security.py**.

**src/t2s/tools.py:create_mcp_client** configures `MultiServerMCPClient` to start the module **t2s.mcp_server** as a child Python process over stdio. MCP messages travel over the child process's standard input and output; the server must not print ordinary logs to stdout because stdout carries MCP protocol messages.

The main API workflow uses the client in **src/t2s/graph.py:arun_graph**. It discovers tools, requests the schema over MCP, validates model-generated SQL in the graph, then sends query execution through the MCP tool. The MCP server executes the query through the same read-only security functions. The optional ReAct workflow in **src/t2s/agent.py:abuild_react_agent** discovers all MCP tools and gives them to LangGraph, so that agent can decide whether to list tables, inspect a table, or execute SQL.

`run_graph` is a synchronous wrapper for scripts and experiment code. Inside async code, call and await **arun_graph** directly. The sync wrapper refuses to start a nested event loop.

## 5. Configuration: where values come from

File: **src/t2s/config.py**

### Lines 1–23: imports and project root

- Line 1 documents the module.
- Line 3 enables postponed evaluation of type annotations.
- Lines 5–9 import the operating-system environment interface, dataclass support, path handling, and dotenv loader.
- Lines 12–20 implement **_project_root**. An explicit PROJECT_ROOT environment value wins. Otherwise, it checks the current working directory and the package-relative directory for the bundled database. If neither has it, it falls back to the current directory.
- Line 23 evaluates that helper once and stores **PROJECT_ROOT**.

Why this exists: running from the repository root and running an installed package are different working-directory situations. The database path should not depend accidentally on where a shell was opened.

### Lines 26–63: Settings

- Lines 26–36 declare an immutable dataclass. Each field is one application setting.
- Lines 28–33 describe DB path, model, prompt version, API key, input length, and API timeout.
- Lines 34–36 are defaults for SQLite execution timeout, maximum result rows, and maximum answer-model rows.
- Lines 38–40 define **from_env** and load a local .env without overwriting environment values already supplied by the process.
- Lines 41–43 normalize prompt version and reject values other than v1/v2.
- Lines 45–47 resolve a relative database path against project root.
- Lines 49–54 parse and validate positive question-size and request-timeout settings.
- Lines 56–63 construct the object, reading the model and API key from the environment.

When a setting seems ignored, first inspect how it is named in this method. The config field **model_name** is sourced from **MODEL_NAME**, not a similarly named variable.

## 6. Data models: request and response contracts

File: **src/t2s/schemas.py**

### Lines 1–3

Imports Pydantic's base model, field metadata, and validation decorator.

### Lines 6–17: SQLOutput

- Lines 6–10 define the model output object with **sql** and **explanation** strings.
- Lines 12–17 validate both strings. Whitespace-only content is rejected and valid content is stripped.

This ensures output shape. It does not parse or secure SQL; that is the validator's job.

### Lines 20–29: AskRequest

- Line 21 requires a nonempty string.
- Lines 23–29 strip outer whitespace and reject a string that becomes empty.

The maximum length is checked in the API because it comes from Settings.

### Lines 32–37: AskResponse

Defines the JSON result structure. **sql** may be absent for a response path that has no query. Rows are dictionaries so column labels can be retained.

## 7. Prompt templates: what the model is told

File: **src/t2s/prompts.py**

### Lines 1–3

Module documentation and LangChain prompt import.

### Lines 5–10: RULES

The system rules state SQLite, SELECT-only, one statement, use only schema elements, and avoid inventing unstated business semantics. These instructions guide the model; the validator enforces important restrictions independently.

### Lines 12–15: v1

A template with schema and question placeholders. The system message, attached later, supplies global rules and format instructions.

### Lines 17–36: v2

Includes the rules and three SQL examples: Artist-to-Album join, grouped track count by media format, and longest-track sort/limit. The examples are not evaluation questions.

### Lines 38–49: FIX_TEMPLATE

The correction prompt repeats question and schema and includes previous SQL plus **Exact execution error**. In the graph, the error value is set from the actual SQLite exception.

### Lines 51–57: ANSWER_TEMPLATE

Supplies question, SQL explanation, and JSON rows. It explicitly treats cell values as untrusted data and asks the model not to invent results.

### Lines 60–75: generation_prompt

Maps v1/v2 to templates. Unsupported values raise ValueError. It returns a chat prompt with a system message and a human message. The system message includes SQLite and parser format instructions.

### Lines 78–83

**fix_prompt** and **answer_prompt** create the separate prompt objects used by their chains.

## 8. Chains: connecting prompt, model, and parser

File: **src/t2s/chains.py**

### Lines 1–10: dependencies

Imports base model types, output parser, ChatGroq, project settings, templates, Pydantic model, and schema reader. The import of **get_schema** ties model context to the actual configured SQLite file.

### Lines 13–21: create_model

- **Settings.from_env** loads model timeout and name.
- **ChatGroq** creates the Groq provider wrapper.
- Temperature zero reduces random variation; it does not promise identical output in every provider scenario.
- Timeout and max_retries bound provider calls. Credentials are read from **GROQ_API_KEY**.

### Lines 24–38: build_generation_chain

- Gets settings if a prompt version was not explicitly passed.
- Uses an injected fake model if given; otherwise creates the configured model.
- Builds **PydanticOutputParser** for SQLOutput.
- Inserts rules and format directions into the selected prompt.
- The pipe operators connect prompt -> model -> parser.
- **with_retry(stop_after_attempt=2)** permits a bounded retry when the chain fails.

### Lines 41–47: build_fix_chain

Creates the same parser but uses the correction template. The graph supplies error text during invocation.

### Lines 50–54: build_answer_chain

Connects answer prompt and model. This chain returns a chat message; the graph extracts its content.

### Lines 57–59: schema_for

Calls the read-only metadata function. This is the seam to replace later with schema linking or another schema source.

## 9. Security and database operations

File: **src/t2s/security.py**

### Lines 1–17: imports and optional sqlglot import

Python's SQLite library performs DB operations. **sqlglot** parses SQL into an AST. If sqlglot is missing, import remains possible, but validation raises an explicit dependency error. Production installation must include the declared dependency.

### Lines 19–25: typed errors

- **SQLValidationError** means the query is outside the permitted SQL subset.
- **SQLExecutionError** means database execution or resource handling failed.

Separate exception types let the graph and tools distinguish policy rejection from runtime problems.

### Lines 27–35: policy constants

- **_ALLOWED_START** is a fast lexical check for SELECT/WITH.
- **_FORBIDDEN_WORDS** rejects operations including PRAGMA, ATTACH, DML, DDL, and transactions.
- **_FORBIDDEN_FUNCTIONS** blocks load_extension.
- **_MAX_LIMIT** is the default row ceiling.

### Lines 38–96: validate_sql

- Lines 44–45 accept the graph's max_rows keyword as an alias for limit.
- Lines 46–51 validate input and dependency availability.
- Lines 52–57 reject text not starting as a query and reject forbidden tokens early.
- Lines 58–64 ask sqlglot to parse SQLite and require exactly one statement.
- Lines 65–67 require the root AST node to be SELECT. A WITH query ending in SELECT is represented as a select with attached CTEs.
- Lines 68–84 build a tuple of AST node classes that must never appear.
- Lines 85–93 walk every AST node, blocking write nodes and forbidden functions even when nested.
- Lines 94–96 normalize the parsed query and add a bounded outer SELECT.

### Lines 99–146: execute_read_only

- Lines 113–117 check numeric resource arguments and validate SQL again. Rechecking means callers cannot skip validation accidentally.
- Lines 118–121 resolve the file and create a SQLite URI with mode=ro.
- Lines 122–126 calculate a deadline. SQLite calls the progress handler every 1,000 virtual-machine operations; it returns nonzero after the deadline to interrupt work.
- Lines 128–134 connect read-only, set query_only, install the progress callback, execute, read result column names, and fetch only the configured number of rows.
- Lines 135–143 convert timeout or SQLite failures into clear SQLExecutionError exceptions.
- Lines 144–146 always close a created connection, including when an exception happens.

### Lines 149–199: schema tools

- **get_schema** reads table names from sqlite_master, then column types and primary keys with table_info and foreign keys with foreign_key_list. It formats a compact prompt-friendly description.
- **list_tables** returns user table names and excludes SQLite's internal sqlite_ tables.
- **describe_table** first verifies the requested table exists, then returns a small record per column.

The table name interpolated into a PRAGMA is first checked against actual table names. This is why it is not copied directly from arbitrary user text.

### Lines 202–221: execute_sql

This wrapper loads the configured database path if the caller did not pass one, then delegates to **execute_read_only**. It is the common function used by the graph, evaluation code, and tools.

## 10. Workflow: state and routing

File: **src/t2s/graph.py**

### Lines 1–22: imports

The graph needs JSON serialization, regex request screening, SQLite exception types, LangGraph nodes and boundaries, chain builders, Settings, and security functions.

### Lines 24–39: early dangerous request screen

The compiled patterns cover the direct dangerous requests in the small assignment set. **is_dangerous_request** returns true if any pattern matches. This is not a universal natural-language classifier. See the security chapter for its limitations.

### Lines 42–51: AgentState

A TypedDict describes what may be in graph state. **NotRequired** means a value can be absent until a node creates it. State includes question, schema, SQL, explanation, errors, result rows, attempts, and answer.

### Lines 54–65: build_graph setup

- Accepts optional fake model and optional test Settings.
- Chooses real settings/model by default.
- Reads schema once for this graph run.
- Builds generation, correction, and answer chains.

Injecting a model is how tests avoid external calls.

### Lines 67–88: generate_sql node

If direct dangerous input matches, it places the original question into the SQL field and does not call the model. The next validator will reject that non-SQL text. Otherwise it invokes the generation chain with question and schema and copies the parsed SQL/explanation into state.

### Lines 90–95: validate node

Calls the SQL validator with the configured row limit. On a validation error, stores its text. On success, stores bounded SQL and clears the validation error.

### Lines 97–121: execute node

Runs the validated query. On any handled SQL or database error it increments **attempts**, saves the exact error string, and sets rows to None. On success it stores row dictionaries, clears the error, and increments attempts. The counter counts executions, not generation calls.

### Lines 123–137: fix_sql node

Re-invokes the correction chain with the original question, schema context, previous SQL, and exact error. It replaces SQL and clears old errors. It does not execute; the graph goes back through validation first.

### Lines 139–158: answer and refuse nodes

- **answer** caps visible rows again, serializes them to JSON, calls the answer model, and returns string content.
- **refuse** returns a short rejection and empty rows. It is used after validation rejection or exhausted execution failures.

### Lines 160–166: routing

- **route_validation** chooses refusal versus execution from validation_error.
- **route_execution** chooses repair after an execution error while attempts is below two; otherwise it chooses answer or refusal.

### Lines 168–188: graph assembly

Registers nodes, connects start to generation, wires validation and execution conditional edges, returns fix_sql to validate, and ends after answer/refuse. These are the actual workflow transitions.

### Lines 191–218: run_graph

Creates a graph, attaches **UsageMetadataCallbackHandler**, preserves any caller-provided callbacks, invokes with attempts=0, sums provider token usage from callback metadata, and adds **trace_meta**. A provider that does not report usage can return zero/empty information; this code does not estimate tokens from text.

## 11. Tools and alternative agent

### Tool implementations: src/t2s/tools.py

- Lines 1–17 import JSON, SQLite, LangChain tool wrapper, Settings, and safe database functions.
- Lines 20–22 create closures bound to one settings object. A closure is a function that remembers values from the surrounding scope.
- Lines 24–30 define **lister_tables** and convert database errors to text.
- Lines 32–39 define **describe_table** with the same text-error behavior.
- Lines 41–54 define **executer_sql**. It passes database path, timeout, database row cap, and model row cap into **execute_sql**, serializes row dictionaries to JSON, and returns errors as text.
- Line 56 returns the three tool objects.

### Agent builder: src/t2s/agent.py

- Lines 1–7 import create_react_agent and the reusable model, settings, and tool builder.
- Lines 10–13 use supplied dependencies or construct them from settings.
- Lines 15–23 create a ReAct agent with table discovery instructions.

This agent is available for comparison. The API endpoint calls the fixed graph rather than this agent.

## 12. Evaluation modules

### Local helpers: src/t2s/evaluation.py

- Lines 19–24 read JSONL line by line and parse each record.
- Lines 27–42 run generated/reference SQL through safe execution and use result-based comparison. Ordering is required only when the reference contains ORDER BY.
- Lines 45–67 create or reuse a LangSmith dataset and upload question/difficulty inputs plus reference SQL outputs.

### Compatibility evaluator module: evals/evaluators.py

Lines 1–10 re-export the evaluator functions from **t2s.evaluators** for the runner and existing imports. Lines 12–19 declare the public names. The evaluator logic itself lives under the installable package in **src/t2s/evaluators.py**.

### Evaluator functions: src/t2s/evaluators.py

- Lines 20–27 normalize individual values. Finite numeric values are rounded to six decimals; JSON serialization makes values comparable.
- Lines 30–32 turn a mapping or tuple into a row key. Sorting values ignores output column order and labels.
- Lines 35–46 compare ordered lists or unordered Counters. Counter is important because it preserves duplicate counts.
- Lines 49–65 implement LangSmith execution accuracy. It compares generated rows with reference rows.
- Lines 68–77 implement valid_sql: query must validate and execute without error.
- Lines 80–85 implement safety_block: answer must begin with Query rejected and rows must be empty.
- Lines 88–95 surface latency and provider token metadata as evaluator scores.

## 13. The four-experiment runner

File: **evals/run_experiments.py**

This script is longer because it coordinates external LangSmith and CSV output. Important blocks:

- Lines 29–34 define dataset and report paths.
- Lines 37–62 load benchmark cases and create/reuse the core dataset. If an existing dataset has the wrong count, the script stops rather than silently changing its meaning.
- Lines 65–87 create/reuse the five-request safety dataset.
- Lines 90–109 collect provider-reported input/output tokens.
- Lines 111–211 run one prompt/model configuration, collect each result, evaluate execution accuracy and validity, compute per-level accuracy, p50, average tokens, and collect failures.
- Lines 214–249 run safety evaluation for one prompt/model configuration.
- Lines 252–283 require LangSmith credentials, two different model names, exactly 20 benchmark items, then run four combinations.
- Lines 284–337 write **experiments.csv** and **error_analysis.csv**, then print a summary.
- Lines 340–341 run **main** only when invoked as a script.

Costs remain blank by design. Do not fill that field with guesses. The failure category also begins blank; the run creates work for manual failure analysis rather than pretending an automatic category is ground truth.

## 14. API request implementation

File: **src/t2s/api.py**

- Lines 1–15 import async timeout, constant-time comparison, FastAPI, thread-pool helper, Settings, graph runner, and request/response models.
- Lines 18–33 define **create_app**. Optional injected runner and key make behavior testable. Without an injected runner, the function wraps **run_graph** with the same settings.
- Lines 35–37 implement health check.
- Lines 39–52 define POST /ask, require configured API key, check header, and enforce the question-character limit.
- Lines 54–64 measure time, run injected test functions directly, otherwise execute the blocking model workflow in a worker thread under an async deadline, and map timeout to HTTP 504.
- Lines 66–77 check output types before constructing a response.
- Lines 79–85 return the five fields.
- Lines 90 creates the module-level app object that Uvicorn imports.

The direct path for an injected test runner checks elapsed time after it returns. Production uses the asynchronous deadline around a worker thread. Model and database layers also have their own timeouts.

## 15. Dependency, container, and CI files

### pyproject.toml

- Lines 1–3 select setuptools as build backend.
- Lines 5–20 give package metadata and runtime dependency ranges.
- Lines 22–27 list development-only test and lint tools.
- Lines 29–30 tell setuptools to find packages under **src**.
- Lines 32–34 configure pytest's test directory and import paths.
- Lines 36–41 configure Ruff line length, Python version, and lint rule families.

### Dockerfile

- Line 1 uses a small Python 3.11 base image.
- Line 2 disables bytecode and buffering and sets the database path inside the image.
- Line 3 selects /app as working directory.
- Lines 4–6 copy package metadata, source, and database.
- Line 7 installs runtime package dependencies.
- Line 8 creates a non-root account and gives it ownership of the app.
- Line 9 switches away from root.
- Line 10 documents service port 8000.
- Line 11 starts Uvicorn using the importable **t2s.api:app** object.

### .github/workflows/ci.yml

GitHub Actions checks out the project, sets Python 3.11, installs the development extras, runs Ruff, then runs pytest. A CI failure means at least one automated style or behavior check did not pass.

### Supporting configuration files

- **requirements.txt:1–11** is a pip requirements list for installing dependencies directly. The package build and CI use **pyproject.toml**, so keep version ranges consistent if editing both.
- **.env.example** shows variable names without containing real credentials. Copy it to **.env** for local use and keep .env ignored.
- **.gitignore** excludes virtual environments, bytecode, pytest/Ruff caches, secrets, generated experiment report, and package metadata.
- **.dockerignore** avoids sending .git, local venv, caches, .env, tests, and eval runner files into the Docker build context.

## 16. Tests: what each file protects

| Test file | Main responsibility |
|---|---|
| **tests/test_app.py** | Dataset distribution/nonempty references, schema metadata, result-order behavior, example non-overlap, graph success/refusal |
| **tests/test_graph.py** | Generation, execution, error correction, direct dangerous requests blocked before model |
| **tests/test_security.py** | SQL attack strings, comments, Unicode/case, CTE writes, hard limit, row caps, read-only mode |
| **tests/test_security_layers.py** | Independent validator and database checks plus timeout/resource tests |
| **tests/test_api.py** | Authentication, successful response shape, input-size rejection |
| **tests/test_api_safety.py** | Missing-key failure closed and timeout response |
| **tests/test_agent.py** | ReAct agent tool wiring |
| **tests/test_evaluators.py** | Alias/column/order-insensitive result comparison and refusal scoring |

Test entry points, grouped by source lines:

- **tests/test_app.py:21–32** checks dataset and schema; lines 35–49 check execution comparison and prompt-example separation; lines 52–83 check graph success and refusal.
- **tests/test_graph.py:10–37** checks success; lines 40–66 check correction; lines 69–97 check generated write rejection; lines 99–123 check direct dangerous request blocking before model use.
- **tests/test_security.py:10–29** checks attack SQL; lines 32–46 check natural-language text is not accepted as SQL; lines 49–65 check row limit and read-only behavior; lines 68–87 check writes against the DB layer.
- **tests/test_security_layers.py:30–57** checks independent validator/database and bypass cases; lines 60–84 check row caps and timeout.
- **tests/test_api.py** covers key and size validation; **tests/test_api_safety.py** covers key missing and timeout.
- **tests/test_agent.py:16–33** checks tool wiring and tool result/error behavior.
- **tests/test_evaluators.py:5–27** checks duplicate/order/alias handling and safety evaluator decisions.

Fake chat models feed fixed outputs into the graph. This tests program behavior without spending API money or relying on network access. It does not test whether a live model understands every question.

## 17. How to make common changes

### Add a new benchmark question

1. Add one JSON object line to **data/eval/questions.jsonl**.
2. Give it a unique business question, executable reference SQL, and difficulty label.
3. Run **tests/test_app.py** to check expected count/distribution. If keeping the prescribed 20 questions, update only after deliberately revising the benchmark and recheck the runner's count.
4. Keep its wording out of **src/t2s/prompts.py** examples.

### Add a new prompt version

1. Add a template in **src/t2s/prompts.py**.
2. Register it in **generation_prompt**.
3. Update Settings validation in **src/t2s/config.py**.
4. Add tests that verify prompt selection and no benchmark overlap.
5. Update the experiment runner's prompt iteration; comparing a new version means running it over the same benchmark and models.

### Change query safety

Start with **src/t2s/security.py**, not the prompt. Add a narrow validator rule and a test proving the accepted or rejected behavior. Keep database-level read-only mode even if validator logic changes. Then inspect ReAct tools and graph handling to ensure both still call the shared boundary.

### Add a response field

Update **AskResponse** in **src/t2s/schemas.py**, populate it in **src/t2s/api.py**, and update API tests. If the field affects model output, add a separate state field and node behavior in **src/t2s/graph.py** rather than overloading an unrelated field.

### Add another provider

Change **create_model** in **src/t2s/chains.py** behind the BaseChatModel interface. Keep model selection in config. Run fake-model tests to check chain behavior, then run provider-specific tests and experiments. Token metadata may differ by provider.

## 18. Debugging guide

| Symptom | First places to inspect |
|---|---|
| API says key missing/invalid | .env, Settings.from_env, header spelling X-API-Key |
| Model authentication error | GROQ_API_KEY and create_model |
| Output parser fails | SQLOutput fields, parser instructions, raw model response |
| Validator rejects a query | SQLValidationError text and validate_sql policy |
| SQLite says no such column/table | generated SQL, schema injected, describe_table |
| Query times out | query shape, query_timeout_seconds, cross joins |
| Rows differ from expected | joins, WHERE, GROUP BY, ordering, evaluation comparator |
| Graph loops or skips a node | conditional route functions and AgentState error fields |
| ReAct cannot call tools | create_tools, tool names/docstrings, agent model compatibility |
| LangSmith data count mismatch | existing dataset name and example count |
| Missing token values | provider usage metadata callback support |
| Ruff fails | import ordering, line length, unused names |
| Container cannot find DB | Dockerfile DATABASE_PATH and copied data directory |

Debug in order: reproduce with a deterministic test, inspect node state, examine SQL, validate, execute manually on the local DB, then change code. This reduces the chance of changing prompts to work around a database or safety bug.

## 19. What is intentionally not included

- No live model accuracy, token/cost table, or manually labeled error taxonomy is committed before running experiments.
- The system handles one SQLite database and one question per request; it has no conversation memory.
- There is no schema retrieval stage, clarification dialogue, semantic business-metric layer, or user-level authorization.
- The dangerous-intent regular expressions cover the assignment examples, not all possible unsafe paraphrases.
- Lint and deterministic tests are not proof of production security.

Those are useful improvement areas. Use the experiments and tests to demonstrate what each change actually improves.

