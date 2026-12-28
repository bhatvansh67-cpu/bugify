import test from "node:test";
import assert from "node:assert/strict";
import { BugifyApiClient } from "../out/apiClient.js";

test("BugifyApiClient forwards API key and parses repositories", async () => {
  const originalFetch = globalThis.fetch;
  let capturedHeaders = {};
  let capturedUrl = "";
  globalThis.fetch = async (url, init) => {
    capturedUrl = String(url);
    capturedHeaders = init?.headers || {};
    return new Response(
      JSON.stringify({ items: [{ id: "repo-1", full_name: "acme/demo", default_branch: "main", connection_status: "connected" }] }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };
  try {
    const client = new BugifyApiClient("http://localhost:8000/", "secret-key");
    const repos = await client.listRepositories();
    assert.equal(capturedUrl, "http://localhost:8000/v1/repositories?page_size=100");
    assert.equal(capturedHeaders["X-API-Key"], "secret-key");
    assert.equal(repos.length, 1);
    assert.equal(repos[0].full_name, "acme/demo");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("BugifyApiClient retrieves findings, regressions, explanation, and AI status", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.includes("/findings/f1/explanation")) {
      return new Response(JSON.stringify({ status: "completed", model_id: "qwen2.5-coder:3b", content: { summary: "ok", observations: [], hypotheses: [], suggested_actions: [], uncertainty: "", limitations: [] } }), { status: 200 });
    }
    if (u.includes("/findings")) {
      return new Response(JSON.stringify({ items: [{ id: "f1", title: "Bare except", file_path: "a.py", start_line: 10 }] }), { status: 200 });
    }
    if (u.includes("/regressions")) {
      return new Response(JSON.stringify([{ id: "c1", baseline_sha: "aaaaaaa", current_sha: "bbbbbbb", environment_compatible: true, compatibility_notes: null, result_summary: { regressions: 1, missing_tests: 0, uncertain: false } }]), { status: 200 });
    }
    if (u.includes("/ai/status")) {
      return new Response(JSON.stringify({ status: "available", provider: "ollama", configured_model: "qwen2.5-coder:3b", message: "ok" }), { status: 200 });
    }
    return new Response("not found", { status: 404 });
  };
  try {
    const client = new BugifyApiClient("http://localhost:8000");
    const findings = await client.listFindings("repo 1");
    assert.equal(findings[0].id, "f1");
    const regs = await client.listRegressions("repo 1");
    assert.equal(regs[0].result_summary.regressions, 1);
    const exp = await client.getFindingExplanation("f1");
    assert.equal(exp.model_id, "qwen2.5-coder:3b");
    const status = await client.getAiStatus();
    assert.equal(status.status, "available");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("BugifyApiClient throws clear error on HTTP failure", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("server error", { status: 500 });
  try {
    const client = new BugifyApiClient("http://localhost:8000");
    await assert.rejects(() => client.listRepositories(), /HTTP 500/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
