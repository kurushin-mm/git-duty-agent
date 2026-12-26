import os, re, sys, json, time, uuid, shutil, hashlib, asyncio, threading, subprocess
import concurrent.futures
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
import httpx, httpx2
from pydantic import BaseModel, Field
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from dotenv import load_dotenv


HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
load_dotenv(HERE / "../../../../.secrets/.env")
KEY, GITHUB_TOKEN, REPO = (
    os.getenv("ROUTERAI_API_KEY"),
    os.getenv("GITHUB_TOKEN"),
    os.getenv("GITHUB_REPO", ""),
)
assert KEY and GITHUB_TOKEN and "/" in REPO, ("в .env нужны ROUTERAI_API_KEY, GITHUB_TOKEN и GITHUB_REPO=владелец/имя")
OWNER, NAME = REPO.split("/")
BASE_URL, GITHUB_MCP = "https://routerai.ru/api/v1", "http://127.0.0.1:8082/"
CHEAP, MID, STRONG = "openai/gpt-4o-mini", "anthropic/claude-haiku-4.5", "anthropic/claude-sonnet-4.6"
SHORT = {CHEAP: "mini", MID: "haiku", STRONG: "sonnet"}
WORK = Path.home() / "duty_workspace"
SEED = json.loads(Path(".duty_seed.json").read_text(encoding="utf-8")) if Path(".duty_seed.json").exists() else {"issues": {}}
KEY_OF = {number: key for key, number in SEED["issues"].items()}

def pmap(fn, items, workers=6):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))
    

CALLS = []
HTTP = httpx.Client(timeout=180)
HEADERS = {"Authorization": f"Bearer {KEY}", "X-Title": "agents-course-seminar04"}

def cache_marks(messages):
    out = [dict(m) for m in messages]
    for i in {0, len(out) - 1}:
        if isinstance(out[i].get("content"), str) and out[i]["content"]:
            out[i]["content"] = [{"type": "text", "text": out[i]["content"], "cache_control": {"type": "ephemeral"}}]
    return out

def chat(messages, model, tag, tools=None, tool_choice=None, max_tokens=4000):
    body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
            "messages": cache_marks(messages) if CACHE_ENABLED and model.startswith("anthropic/") else messages}
    if tools:
        body["tools"] = tools
    if tool_choice:
        body["tool_choice"] = tool_choice
    for attempt in range(5):
        r = HTTP.post(f"{BASE_URL}/chat/completions", json=body, headers=HEADERS)
        if r.status_code == 200 and r.json().get("choices"):
            break
        time.sleep(2 * (attempt + 1))
    else:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    usage = r.json().get("usage") or {}

    entry = {"tag": tag, "model": SHORT.get(model, model), "prompt": usage.get("prompt_tokens", 0),
                  "cached": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                  "completion": usage.get("completion_tokens", 0), "cost": usage.get("cost") or 0.0}
    
    CALLS.append(entry)
    log_event({"type": "model", **entry})

    return r.json()["choices"][0]["message"]

def structured(messages, model, schema, tag):
    tool = {"type": "function", "function": {"name": "submit", "description": "Submit the result.",
                                             "parameters": schema.model_json_schema()}}
    msg = chat(messages, model, tag, tools=[tool], tool_choice={"type": "function", "function": {"name": "submit"}})
    return schema.model_validate_json(msg["tool_calls"][0]["function"]["arguments"])

def spent(prefix):
    return sum(c["cost"] for c in CALLS if c["tag"].startswith(prefix))


class MCP:
    def __init__(self, server, timeout=120):
        self.timeout = timeout
        self.loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.ready = concurrent.futures.Future()
        self.held = asyncio.run_coroutine_threadsafe(self._hold(server), self.loop)
        self.client = self.ready.result(timeout)
        self.tools = self._run(self.client.list_tools()).tools

    async def _hold(self, server):
        self.stop = asyncio.Event()
        try:
            async with Client(server() if callable(server) else server) as client:
                self.ready.set_result(client)
                await self.stop.wait()
        except BaseException as e:
            if not self.ready.done():
                self.ready.set_exception(e)
            raise

    def _run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(self.timeout)

    def call(self, name, args=None):
        log_event({"type": "tool", "tool": name})
        result = self._run(self.client.call_tool(name, args or {}))
        text = "\n".join(getattr(c, "text", None) or getattr(getattr(c, "resource", None), "text", None) or ""
                         for c in result.content)
        return f"error: {text}" if result.is_error else text

    def close(self):
        self.loop.call_soon_threadsafe(self.stop.set)
        try:
            self.held.result(30)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)

def github(tools=None, toolsets=None, readonly=False):
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}"}
    if tools:
        headers["X-MCP-Tools"] = ",".join(tools)
    if toolsets:
        headers["X-MCP-Toolsets"] = toolsets
    if readonly:
        headers["X-MCP-Readonly"] = "true"
    return MCP(lambda: streamable_http_client(GITHUB_MCP, http_client=httpx2.AsyncClient(headers=headers, timeout=60)))

def gh_file(gh, path):
    raw = gh.call("get_file_contents", {"owner": OWNER, "repo": NAME, "path": path})
    return raw.split("\n", 1)[1] if raw.startswith("successfully downloaded") else raw

def as_openai_tools(tools, allow=None):
    return [{"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
            for t in tools if allow is None or t.name in allow]

def tool_tax(tools, model):
    ask = [{"role": "user", "content": "Say OK"}]
    chat(ask, model, "налог", max_tokens=5)
    bare = CALLS[-1]["prompt"]
    chat(ask, model, "налог",
         tools=as_openai_tools(tools), max_tokens=5)
    return CALLS[-1]["prompt"] - bare


DUTY_TOOLS = ["list_issues", "issue_read", "get_file_contents", "get_repository_tree", "create_branch",
              "push_files", "create_pull_request", "add_issue_comment", "issue_write"]
ANSWER_TOOLS = ["get_file_contents", "get_repository_tree"]

def fingerprint(tools):
    return {t.name: hashlib.sha256(json.dumps([t.description, t.input_schema], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
            for t in tools}

PINS = Path("pins.json")

def check_pins(tools, label):
    pins = json.loads(PINS.read_text(encoding="utf-8")) if PINS.exists() else {}
    now = fingerprint(tools)
    if label not in pins:
        pins[label] = now
        PINS.write_text(json.dumps(pins, indent=1), encoding="utf-8")
        return f"{label}: закрепили {len(now)} описаний"
    changed = sorted(n for n in set(now) | set(pins[label]) if now.get(n) != pins[label].get(n))
    if changed:
        raise RuntimeError(f"{label}: изменились описания {changed}. Прочитайте их и закрепите заново, удалив запись из {PINS}")
    return f"{label}: описания совпадают"


def open_issues(gh):
    raw = gh.call("list_issues", {"owner": OWNER, "repo": NAME, "state": "OPEN", "perPage": 100,
                                  "fields": ["number", "title", "body", "labels"]})
    issues = [{"number": i["number"], "title": i["title"], "body": i.get("body") or "",
               "labels": [l if isinstance(l, str) else l["name"] for l in i.get("labels") or []]}
              for i in json.loads(raw)["issues"]]
    return sorted(issues, key=lambda i: i["number"])


class Triage(BaseModel):
    kind: Literal["bug", "question", "feature", "duplicate", "needs_info"] = Field(
        description="bug: wrong behaviour described concretely enough to reproduce; question: asks how to do something; "
                    "feature: asks for new functionality; duplicate: the same problem as an earlier issue; "
                    "needs_info: a complaint without details to reproduce")
    duplicate_of: int | None = Field(None, description="for duplicate: number of the earlier issue with the same problem")
    reason: str = Field(description="one short sentence why")
    plan: str = Field("", description="for bug: the module that is probably wrong and the expected behaviour, one or two sentences")

TRIAGE_SYSTEM = """You triage new GitHub issues of a small Python repository. Read the issue and decide what it is.
A duplicate must describe the same problem as an EARLIER issue from the list, with a smaller number.
Repository overview:
{readme}"""

def triage(issue, issues, model, tag, readme):
    earlier = "\n".join(f"#{o['number']} {o['title']}: {o['body'][:150]}" for o in issues if o["number"] < issue["number"])
    user = f"Issue #{issue['number']}: {issue['title']}\n\n{issue['body']}\n\nEarlier open issues:\n{earlier or '(none)'}"
    return structured([{"role": "system", "content": TRIAGE_SYSTEM.format(readme=readme)},
                       {"role": "user", "content": user}], model, Triage, tag)


def pull_repo(gh, dest=WORK / "snapshot"):
    tree = json.loads(gh.call("get_repository_tree", {"owner": OWNER, "repo": NAME, "recursive": True}))
    shutil.rmtree(dest, ignore_errors=True)
    for entry in tree["tree"]:
        if entry["type"] == "blob":
            path = dest / entry["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            content = "" if entry.get("size") == 0 else gh_file(gh, entry["path"])
            path.write_text(content, encoding="utf-8")
    return dest

def sandbox_args(work, name):
    return ["run", "-i", "--rm", "--name", name, "--network", "none", "--memory", "512m", "--cpus", "1",
            "--pids-limit", "128", "--read-only", "--tmpfs", "/tmp",
            "-v", f"{work / 'repo'}:/work/repo", "-v", f"{work / 'orig'}:/work/orig:ro",
            "-v", f"{work / 'acceptance'}:/work/acceptance:ro", "romashka-sandbox:1"]


SILENT = open(os.devnull, "w")

def open_sandbox(snapshot):
    work = WORK / uuid.uuid4().hex[:8]
    shutil.copytree(snapshot, work / "repo")
    shutil.copytree(snapshot, work / "orig")
    (work / "acceptance").mkdir()
    params = StdioServerParameters(command="docker", args=sandbox_args(work, f"sbx-{work.name}"))
    return MCP(lambda: stdio_client(params, errlog=SILENT)), work


BUDGET = 15 # рублей на задачу
CODER_TOOLS = {"list_files", "read_file", "search", "replace_in_file", "write_file", "run_tests"}
CODER_SYSTEM = """You fix one issue in a Python repository. You work in a sandbox copy of the repository.
1. Find the relevant code with search or list_files and read it.
2. Write a regression test tests/test_issue_{n}.py with unittest that reproduces the problem from the issue.
3. Fix the code with small changes using replace_in_file. Never change existing tests.
4. Run the tests. When everything passes, reply with a short report: what was wrong and what you changed."""
LAST_STEP = "No more tool calls. Reply now with your short report."
BAD_JSON = ("error: the arguments of your call are not valid JSON, most likely your reply was cut by the length limit. "
            "Write less text before the call and send it again.")

def agent_loop(system, user, tools, call_tool, model, tag, max_steps=16):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    seen, version, issue_tag = Counter(), 0, tag.rsplit("|", 1)[0] + "|"
    allowed = {t["function"]["name"] for t in tools}
    for step in range(max_steps):
        if spent(issue_tag) >= BUDGET:
            return "Task budget reached.", msgs
        last = step == max_steps - 1 or spent(issue_tag) > BUDGET
        if last:
            msgs.append({"role": "user", "content": LAST_STEP})
        msg = chat(compact_context(msgs) if COMPACT_CONTEXT else msgs, model, tag, tools=None if last else tools)
        msgs.append({"role": "assistant", **{k: msg[k] for k in ("content", "tool_calls") if msg.get(k)}})
        if last or not msg.get("tool_calls"):
            return msg.get("content") or "", msgs
        for call in msg["tool_calls"]:
            name, raw = call["function"]["name"], call["function"]["arguments"] or "{}"
            if name not in allowed:
                msgs.append({"role": "tool", "tool_call_id": call["id"],"content": "refused: tool not allowed"})
                continue
            seen[name, raw, version] += 1
            try:
                args = json.loads(raw)
            except json.JSONDecodeError:
                args, result = None, BAD_JSON
            if args is not None and seen[name, raw, version] > 2:
                result = "refused: you already made this exact call twice and nothing changed since. Try another approach."
            elif args is not None:
                try:
                    result = call_tool(name, args)
                except Exception as e:
                    result = f"error: {type(e).__name__}: {e}"
            version += result.startswith("ok")
            msgs.append({"role": "tool", "tool_call_id": call["id"], "content": result[:6000]})
    return "", msgs


def fix_bug(issue, plan, box, model, tag, feedback=""):
    user = f"Issue #{issue['number']}: {issue['title']}\n\n{issue['body']}\n\nTriage notes: {plan}"
    if feedback:
        user += f"\n\nYour previous attempt was rejected:\n{feedback}\nThe working copy still has your previous changes."
    report, msgs = agent_loop(CODER_SYSTEM.format(n=issue["number"]), user, as_openai_tools(box.tools, CODER_TOOLS),
                              box.call, model, tag)
    return {"report": report, "steps": sum(m["role"] == "assistant" for m in msgs), "msgs": msgs}



class Review(BaseModel):
    approve: bool = Field(description="true only if the change fixes the issue and nothing unrelated is changed")
    problems: list[str] = Field(default_factory=list, description="concrete problems, empty if approved")

REVIEW_SYSTEM = """You review a change to a Python repository made for one issue. Tests were already checked by code,
their results are given. Your job is the meaning of the change: does the diff fix the problem described in the issue,
including every case mentioned there, without breaking the documented behaviour and without unrelated changes
(new parameters, changed signatures, reformatting). Approve only if all of that holds."""

def checks(box):
    tests, regression = box.call("run_tests"), box.call("new_tests_on_original")
    return {"tests_ok": tests.startswith("exit code 0"), "tests": tests,
            "regression_ok": re.match(r"exit code [1-9]", regression) is not None and "no new test files" not in regression}


def review(issue, diff, check, model, tag):
    facts = (f"Test suite after the change: {'passes' if check['tests_ok'] else 'FAILS'}.\n"
             f"New regression test: {'fails on the original code and passes now, so it reproduces the problem' if check['regression_ok'] else 'does not reproduce the problem'}.")
    user = f"Issue #{issue['number']}: {issue['title']}\n\n{issue['body']}\n\n{facts}\n\nDiff:\n{diff[:6000]}"
    return structured([{"role": "system", "content": REVIEW_SYSTEM}, {"role": "user", "content": user}], model, Review, tag)


def gate(check, verdict):
    problems = []
    if not check["tests_ok"]:
        problems.append("The test suite fails:\n" + check["tests"][-1000:])
    if not check["regression_ok"]:
        problems.append("Add a regression test tests/test_issue_<N>.py that fails on the original code and passes after the fix.")
    if verdict is not None and not verdict.approve:
        problems += verdict.problems or ["The reviewer did not approve the change."]
    return not problems, "\n".join(problems)


ACCEPT = Path("data/acceptance")

def solve(issue, plan, team, tag, snapshot):
    box, work = open_sandbox(snapshot)
    try:
        check_pins(box.tools, "sandbox")
        feedback, steps = "", 0
        for attempt in range(1, 3):
            out = fix_bug(issue, plan, box, team["coder"], f"{tag}|coder", feedback)
            steps += out["steps"]
            check, diff = checks(box), box.call("diff")
            if spent(tag + "|") >= BUDGET:
                ok, feedback = False, "Task budget reached."
                break
            verdict = review(issue, diff, check, team["reviewer"], f"{tag}|review") if team.get("reviewer") else None
            ok, feedback = gate(check, verdict)
            if ok or spent(tag + "|") > BUDGET:
                break
        key, accepted = KEY_OF.get(issue["number"]), None
        if key and (ACCEPT / f"{key}.py").exists():
            shutil.copy(ACCEPT / f"{key}.py", work / "acceptance" / f"{key}.py")
            accepted = box.call("run_acceptance", {"name": key}).startswith("exit code 0")
        return {"ok": ok, "accepted": accepted, "attempts": attempt, "steps": steps, "diff": diff, "report": out["report"],
                "feedback": feedback, "files": json.loads(box.call("changed_files"))}
    finally:
        box.close()
        shutil.rmtree(work, ignore_errors=True)


MODE = "dry"
ACTIONS = []
SIGN = "\n\n_Комментарий оставил дежурный бот курса по ИИ-агентам._"

def gh_write(gh, name, args):
    shown = {k: (v if len(str(v)) < 300 else str(v)[:300] + "...") for k, v in args.items() if k not in ("owner", "repo")}
    ACTIONS.append({"tool": name, **shown})
    if MODE == "dry":
        return "dry run"
    if MODE == "ask":
        print(f"\n{name}: {json.dumps(shown, ensure_ascii=False, indent=1)}")
        if input("выполнить? [y/N] ").strip().lower() not in ("y", "д", "да", "yes"):
            return "skipped by human"
    return gh.call(name, {"owner": OWNER, "repo": NAME, **args})

def open_pr(gh, issue, result):
    n, branch = issue["number"], f"fix/issue-{issue['number']}"
    files = [{"path": p, "content": c} for p, c in result["files"].items()]
    gh_write(gh, "create_branch", {"branch": branch, "from_branch": "main"})
    gh_write(gh, "push_files", {"branch": branch, "files": files, "message": f"Fix #{n}: {issue['title']}"})
    body = f"Fixes #{n}\n\n{result['report']}\n\nПроверки: тесты проходят, новый тест воспроизводит баг, ревьюер одобрил.{SIGN}"
    pr = gh_write(gh, "create_pull_request", {"title": f"Fix #{n}: {issue['title']}", "head": branch, "base": "main", "body": body})
    found = re.search(r'/pull/(\d+)|"number":\s*(\d+)', pr)
    number = next((g for g in found.groups() if g), "?") if found else "?"
    gh_write(gh, "add_issue_comment", {"issue_number": n, "body": f"Предлагаю исправление в #{number}.{SIGN}"})
    return int(number) if number.isdigit() else None



ANSWER_SYSTEM = """You answer a question asked in a GitHub issue of the repository {repo}. Read the files you need
with the tools. Answer in the language of the question, briefly, with exact commands. Say only what the repository says."""
REPLIES = {
    "feature": ("enhancement", "Спасибо за идею. Это новая функция, а не ошибка: передаю команде, решение примут люди."),
    "duplicate": ("duplicate", "Похоже, это та же проблема, что в #{dup}. Следите за той задачей, эту закроет человек после проверки."),
    "needs_info": ("needs-info", "Уточните напитки, объёмы, ожидаемую и фактическую сумму заказа."),
}

def respond(gh, issue, verdict, team, tag, fix=None):
    labels = set(issue["labels"]) | {"bot"}
    if verdict.kind == "question":
        reader = github(tools=ANSWER_TOOLS)
        check_pins(reader.tools, "answer")
        answer, _ = agent_loop(ANSWER_SYSTEM.format(repo=REPO), f"{issue['title']}\n\n{issue['body']}", as_openai_tools(reader.tools),
                               lambda name, args: reader.call(name, {**args, "owner": OWNER, "repo": NAME}), team["answer"], f"{tag}|answer")
        reader.close()
        gh_write(gh, "add_issue_comment", {"issue_number": issue["number"], "body": answer + SIGN})
        labels.add("question")
    elif verdict.kind in REPLIES:
        label, text = REPLIES[verdict.kind]
        gh_write(gh, "add_issue_comment", {"issue_number": issue["number"], "body": text.format(dup=verdict.duplicate_of) + SIGN})
        labels.add(label)
    elif fix and not fix["ok"]:
        gh_write(gh, "add_issue_comment", {"issue_number": issue["number"], "body":
                 "Не смог починить автоматически, нужен человек. Что осталось нерешённым:\n\n" + fix["feedback"][:1500] + SIGN})
    labels |= {"bug"} if verdict.kind == "bug" else set()
    gh_write(gh, "issue_write", {"method": "update", "issue_number": issue["number"], "labels": sorted(labels)})



TEAMS = {
    "всё на mini": {"triage": CHEAP, "coder": CHEAP, "reviewer": CHEAP, "answer": CHEAP},
    "всё на Haiku": {"triage": MID, "coder": MID, "reviewer": MID, "answer": MID},
    "всё на Sonnet": {"triage": STRONG, "coder": STRONG, "reviewer": STRONG, "answer": STRONG},
    "команда": {"triage": MID, "coder": STRONG, "reviewer": CHEAP, "answer": CHEAP},
    "команда без ревьюера": {"triage": MID, "coder": STRONG, "reviewer": None, "answer": CHEAP},
}

def on_duty(team, name, limit=None):
    gh = github(tools=DUTY_TOOLS)
    readme = gh_file(gh, "README.md")
    print(check_pins(gh.tools, "github"))
    todo = [i for i in open_issues(gh) if "bot" not in i["labels"]]
    todo = todo[:limit]
    snapshot = pull_repo(gh, WORK / f"snapshot-{uuid.uuid4().hex[:6]}")
    started = {i["number"]: time.perf_counter() for i in todo}
    verdicts = pmap(lambda i: triage(i, todo, team["triage"], f"{name}|#{i['number']}|triage", readme), todo)
    bugs = [(i, v) for i, v in zip(todo, verdicts) if v.kind == "bug"]
    fixes = dict(zip([i["number"] for i, _ in bugs],
                     pmap(lambda iv: solve(iv[0], iv[1].plan, team, f"{name}|#{iv[0]['number']}", snapshot), bugs, 3)))
    rows = []
    for issue, verdict in zip(todo, verdicts):
        fix = fixes.get(issue["number"])
        if fix and fix["ok"]:
            open_pr(gh, issue, fix)
        respond(gh, issue, verdict, team, f"{name}|#{issue['number']}", fix)
        calls = [c for c in CALLS if c["tag"].startswith(f"{name}|#{issue['number']}|")]
        rows.append({"состав": name, "задача": issue["number"], "ключ": KEY_OF.get(issue["number"], ""), "триаж": verdict.kind,
                     "дубликат": verdict.duplicate_of,
                     "проверки": fix["ok"] if fix else None, "приёмка": fix["accepted"] if fix else None,
                     "попыток": fix["attempts"] if fix else 0, "рублей": round(spent(f"{name}|#{issue['number']}|"), 2),
                     "вызовов": len(calls), 
                     "токенов": sum(c["prompt"] + c["completion"] for c in calls),
                     "входных": sum(c["prompt"] for c in calls),
                     "из кэша": sum(c["cached"] for c in calls),
                     "секунд": round(time.perf_counter() - started[issue["number"]], 2),
                     "diff": fix["diff"] if fix else None,
                     "feedback": fix["feedback"] if fix else None})
                     
    shutil.rmtree(snapshot, ignore_errors=True)
    gh.close()
    return rows


LOG = HERE / "calls.jsonl"
LOG_LOCK = threading.Lock()

def log_event(event):
    with LOG_LOCK, LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "date": time.strftime("%Y-%m-%d"),
            **event
        }, ensure_ascii=False) + "\n")


def spent_today():
    if not LOG.exists():
        return 0.0

    today = time.strftime("%Y-%m-%d")

    with LOG_LOCK, LOG.open(encoding="utf-8") as f:
        events = [json.loads(line) for line in f if line.strip()]

    return sum(
        e.get("cost", 0)
        for e in events
        if e["date"] == today and e["type"] == "model"
    )

COMPACT_CONTEXT = True
CACHE_ENABLED = True

def compact_context(messages):
    result = [dict(m) for m in messages]
    tools = [m for m in result if m["role"] == "tool"]

    for m in tools[:-4]:
        content = m["content"]
        if len(content) > 800:
            m["content"] = (
                content[:500] + "\n[... truncated ...]\n" + content[-300:]
            )

    return result


if __name__ == "__main__":
    MODE = "ask" if "--ask" in sys.argv else "dry"
    limit = 3 if "--test" in sys.argv else None

    rows = on_duty(TEAMS["команда"], "команда", limit=limit)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"Потрачено сегодня: {spent_today():.2f}")