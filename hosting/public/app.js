"use strict";

const $ = (id) => document.getElementById(id);
const history = [];
let activeRun = null;

const LABELS = {
  success: "成功",
  http_error: "HTTPエラー",
  client_timeout: "クライアント側タイムアウト",
  user_abort: "手動中止",
  network_error: "通信エラー",
  invalid_response: "応答不正",
};

function readInput() {
  let url;
  try {
    url = new URL($("api-url").value.trim());
  } catch {
    throw new Error("API URLが正しくありません。");
  }
  const isLocal = ["localhost", "127.0.0.1"].includes(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && isLocal)) {
    throw new Error("API URLはhttpsで指定してください（localhostのみhttp可）。");
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new Error("API URLに認証情報・クエリ・フラグメントを含めないでください。");
  }
  const readNumber = (id, min, max, label) => {
    const raw = $(id).value;
    const value = Number(raw);
    if (raw === "" || !Number.isInteger(value) || value < min || value > max) {
      throw new Error(`${label}は${min}〜${max}の整数で指定してください。`);
    }
    return value;
  };
  const token = $("token").value.trim();
  if (!/^[\x21-\x7e]*$/.test(token)) throw new Error("トークンは半角英数字と記号で指定してください。");
  return {
    url,
    token,
    delay: readNumber("delay", 0, 120, "サーバ待機時間"),
    limit: readNumber("limit", 1, 180, "クライアント待機上限"),
    testCase: $("test-case").value || "MANUAL",
  };
}

function newTestId(testCase) {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15);
  const random = crypto.getRandomValues(new Uint32Array(1))[0].toString(16).padStart(8, "0");
  return `${testCase}-${stamp}Z-${random}`;
}

async function runTest({ url, token, delay, limit, testCase }, controller) {
  // The token is deliberately not recorded.
  const record = {
    test_id: newTestId(testCase),
    test_case: testCase,
    api_url: url.href,
    page_origin: location.origin,
    delay_seconds: delay,
    client_limit_seconds: limit,
    started_at: new Date().toISOString(),
    finished_at: null,
    elapsed_seconds: null,
    http_status: null,
    outcome: null,
    error: null,
    response: null,
  };
  const target = new URL(url);
  target.search = new URLSearchParams({ delay, id: record.test_id });

  const start = performance.now();
  // The limit covers headers and body, like curl --max-time.
  const timer = setTimeout(() => controller.abort("client_timeout"), limit * 1000);
  try {
    // Without a token there are no custom headers, so this stays a CORS "simple
    // request" without preflight. The token is for the same-origin rewrites path.
    const response = await fetch(target, {
      signal: controller.signal, mode: "cors", credentials: "omit", cache: "no-store", redirect: "error",
      headers: token ? { "X-Lab-Token": token } : {},
    });
    record.http_status = response.status;
    const text = await response.text();
    try {
      record.response = JSON.parse(text);
    } catch {
      record.response = text.slice(0, 500);
    }
    if (!response.ok) {
      record.outcome = "http_error";
      record.error = record.response?.error ?? `HTTP ${response.status}`;
    } else if (record.response?.result === "ok" && record.response.id === record.test_id) {
      record.outcome = "success";
    } else {
      record.outcome = "invalid_response";
      record.error = "HTTP 2xxですが、応答の試験IDまたは結果が一致しません。";
    }
  } catch (error) {
    if (controller.signal.aborted) {
      record.outcome = controller.signal.reason;
      record.error = record.outcome === "client_timeout"
        ? `AbortControllerが上限${limit}秒で中断しました。サーバ側の処理は継続している可能性があります。`
        : "利用者が中止しました。サーバ側の処理は継続している可能性があります。";
    } else {
      record.outcome = "network_error";
      record.error = `${error.name}: ${error.message}。HTTPステータスは取得できません。CORSヘッダのないエラー応答・TLS・ネットワークなどが候補です。curlとログで切り分けてください。`;
    }
  } finally {
    clearTimeout(timer);
    record.elapsed_seconds = Math.round(performance.now() - start) / 1000;
    record.finished_at = new Date().toISOString();
  }
  return record;
}

function addRow(record) {
  const row = $("history").insertRow(0);
  const cells = [
    record.test_id,
    LABELS[record.outcome],
    record.http_status ?? "不明",
    `${record.elapsed_seconds.toFixed(3)}秒`,
    `${record.delay_seconds} / ${record.client_limit_seconds}秒`,
    record.started_at,
    record.finished_at,
    record.error ?? `サーバ処理 ${record.response.elapsed_seconds}秒`,
  ];
  for (const value of cells) row.insertCell().textContent = value;
  row.cells[1].className = record.outcome === "success" ? "ok" : "bad";
  $("empty").hidden = true;
  $("save").disabled = false;
}

$("test-case").addEventListener("change", (event) => {
  const { delay, limit } = event.target.selectedOptions[0].dataset;
  if (delay !== undefined) {
    $("delay").value = delay;
    $("limit").value = limit;
  }
});

// Editing a preset value makes it a manual run, so case IDs stay trustworthy.
for (const id of ["delay", "limit"]) {
  $(id).addEventListener("input", () => { $("test-case").value = ""; });
}

$("test-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (activeRun) return;
  let input;
  try {
    input = readInput();
  } catch (error) {
    $("status").textContent = error.message;
    return;
  }

  activeRun = new AbortController();
  $("run").disabled = true;
  $("abort").disabled = false;
  const start = performance.now();
  const showProgress = () => {
    $("status").textContent = `実行中… ${Math.floor((performance.now() - start) / 1000)}秒`;
  };
  showProgress();
  const ticker = setInterval(showProgress, 1000);

  const record = await runTest(input, activeRun);
  clearInterval(ticker);
  history.push(record);
  addRow(record);
  $("status").textContent = `${LABELS[record.outcome]}（${record.elapsed_seconds.toFixed(3)}秒）`;
  activeRun = null;
  $("run").disabled = false;
  $("abort").disabled = true;
});

$("abort").addEventListener("click", () => activeRun?.abort("user_abort"));

$("save").addEventListener("click", () => {
  const data = { exported_at: new Date().toISOString(), user_agent: navigator.userAgent, results: history };
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  link.download = `timeout-results-${Date.now()}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
