import * as path from "path";
import * as cp from "child_process";
import * as vscode from "vscode";
import { BugifyApiClient, BugifyComparison, BugifyFinding } from "./apiClient";

function getConfig() {
  const cfg = vscode.workspace.getConfiguration("bugify");
  return {
    apiUrl: cfg.get<string>("apiUrl", "http://localhost:8000"),
    dashboardUrl: cfg.get<string>("dashboardUrl", "http://localhost:3000"),
    repositoryId: cfg.get<string>("repositoryId", ""),
    apiKey: cfg.get<string>("apiKey", ""),
  };
}

function getCurrentHeadSha(): string | null {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) return null;
  try {
    return cp.execSync("git rev-parse HEAD", { cwd: folder.uri.fsPath, encoding: "utf-8" }).trim();
  } catch {
    return null;
  }
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

class FindingsProvider implements vscode.TreeDataProvider<vscode.TreeItem> {
  private readonly _onDidChange = new vscode.EventEmitter<vscode.TreeItem | undefined>();
  readonly onDidChangeTreeData = this._onDidChange.event;
  items: BugifyFinding[] = [];
  staleMessage: string | null = null;

  refresh(findings: BugifyFinding[], staleMessage: string | null) {
    this.items = findings;
    this.staleMessage = staleMessage;
    this._onDidChange.fire(undefined);
  }

  getTreeItem(element: vscode.TreeItem): vscode.TreeItem {
    return element;
  }

  getChildren(): vscode.TreeItem[] {
    const out: vscode.TreeItem[] = [];
    if (this.staleMessage) {
      const warn = new vscode.TreeItem(this.staleMessage, vscode.TreeItemCollapsibleState.None);
      warn.iconPath = new vscode.ThemeIcon("warning");
      warn.command = { command: "bugify.refreshFindings", title: "Refresh Findings" };
      out.push(warn);
    }
    if (this.items.length === 0) {
      const empty = new vscode.TreeItem("No findings loaded. Run Refresh Findings.", vscode.TreeItemCollapsibleState.None);
      empty.iconPath = new vscode.ThemeIcon("info");
      out.push(empty);
      return out;
    }
    for (const f of this.items) {
      const item = new vscode.TreeItem(f.title, vscode.TreeItemCollapsibleState.None);
      item.description = `${f.file_path}:${f.start_line} · ${f.priority}`;
      item.tooltip = `${f.rule_id} (${f.evidence_basis}, ${f.confidence} confidence)\n${f.description}`;
      item.iconPath = new vscode.ThemeIcon(
        f.priority === "critical" || f.priority === "high" ? "error" : "warning"
      );
      item.command = {
        command: "bugify.explainFinding",
        title: "Explain Finding",
        arguments: [f],
      };
      out.push(item);
    }
    return out;
  }
}

class RegressionsProvider implements vscode.TreeDataProvider<vscode.TreeItem> {
  private readonly _onDidChange = new vscode.EventEmitter<vscode.TreeItem | undefined>();
  readonly onDidChangeTreeData = this._onDidChange.event;
  items: BugifyComparison[] = [];

  refresh(comparisons: BugifyComparison[]) {
    this.items = comparisons;
    this._onDidChange.fire(undefined);
  }

  getTreeItem(element: vscode.TreeItem): vscode.TreeItem {
    return element;
  }

  getChildren(): vscode.TreeItem[] {
    if (this.items.length === 0) {
      const empty = new vscode.TreeItem("No regressions recorded.", vscode.TreeItemCollapsibleState.None);
      empty.iconPath = new vscode.ThemeIcon("check");
      return [empty];
    }
    return this.items.map((c) => {
      const label = `${c.baseline_sha.slice(0, 7)} → ${c.current_sha.slice(0, 7)}`;
      const item = new vscode.TreeItem(label, vscode.TreeItemCollapsibleState.None);
      const count = c.result_summary.regressions || 0;
      item.description = c.result_summary.uncertain ? "uncertain" : `${count} regression(s)`;
      item.iconPath = new vscode.ThemeIcon(count > 0 ? "diff-removed" : "question");
      item.command = { command: "bugify.openDashboard", title: "Open Dashboard" };
      return item;
    });
  }
}

export function activate(context: vscode.ExtensionContext) {
  const findingsProvider = new FindingsProvider();
  const regressionsProvider = new RegressionsProvider();
  const diagnostics = vscode.languages.createDiagnosticCollection("bugify");

  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("bugifyFindings", findingsProvider),
    vscode.window.registerTreeDataProvider("bugifyRegressions", regressionsProvider),
    diagnostics
  );

  const refreshAll = async () => {
    const cfg = getConfig();
    if (!cfg.repositoryId) {
      vscode.window.showInformationMessage("Bugify: Configure a repository first using 'Repository Intelligence: Connect'.");
      return;
    }
    const client = new BugifyApiClient(cfg.apiUrl, cfg.apiKey);
    try {
      const [findings, comparisons] = await Promise.all([
        client.listFindings(cfg.repositoryId),
        client.listRegressions(cfg.repositoryId),
      ]);

      const headSha = getCurrentHeadSha();
      const analyzedSha = findings.find((f) => f.commit_sha)?.commit_sha || null;
      const isStale = Boolean(headSha && analyzedSha && headSha !== analyzedSha);
      const staleMsg = isStale
        ? `Stale results: analyzed ${analyzedSha?.slice(0, 7)} vs HEAD ${headSha?.slice(0, 7)}. Click to refresh.`
        : null;

      findingsProvider.refresh(findings, staleMsg);
      regressionsProvider.refresh(comparisons);

      // Only apply editor diagnostics when revision mapping matches HEAD
      diagnostics.clear();
      const folder = vscode.workspace.workspaceFolders?.[0];
      if (folder && !isStale) {
        const byFile = new Map<string, vscode.Diagnostic[]>();
        for (const f of findings) {
          if (f.review_status === "dismissed") continue;
          const uri = vscode.Uri.file(path.join(folder.uri.fsPath, f.file_path));
          const range = new vscode.Range(Math.max(0, f.start_line - 1), 0, Math.max(0, f.end_line - 1), 200);
          const sev =
            f.priority === "critical" || f.priority === "high"
              ? vscode.DiagnosticSeverity.Error
              : f.priority === "medium"
              ? vscode.DiagnosticSeverity.Warning
              : vscode.DiagnosticSeverity.Information;
          const diag = new vscode.Diagnostic(range, `[${f.rule_id}] ${f.title}`, sev);
          diag.source = "Bugify";
          const list = byFile.get(uri.fsPath) || [];
          list.push(diag);
          byFile.set(uri.fsPath, list);
        }
        for (const [fsPath, list] of byFile.entries()) {
          diagnostics.set(vscode.Uri.file(fsPath), list);
        }
      }
    } catch (err) {
      vscode.window.showErrorMessage(
        `Bugify: Failed to refresh findings (${err instanceof Error ? err.message : String(err)}).`
      );
    }
  };

  context.subscriptions.push(
    vscode.commands.registerCommand("bugify.connect", async () => {
      const cfg = getConfig();
      const client = new BugifyApiClient(cfg.apiUrl, cfg.apiKey);
      try {
        const repos = await client.listRepositories();
        if (repos.length === 0) {
          vscode.window.showWarningMessage("Bugify: No connected repositories found on the backend.");
          return;
        }
        const picked = await vscode.window.showQuickPick(
          repos.map((r) => ({ label: r.full_name, description: r.id, id: r.id })),
          { placeHolder: "Select a Bugify repository" }
        );
        if (!picked) return;
        await vscode.workspace.getConfiguration("bugify").update("repositoryId", picked.id, vscode.ConfigurationTarget.Workspace);
        vscode.window.showInformationMessage(`Bugify: Connected to ${picked.label}.`);
        await refreshAll();
      } catch (err) {
        vscode.window.showErrorMessage(
          `Bugify: Could not reach backend at ${cfg.apiUrl} (${err instanceof Error ? err.message : String(err)}).`
        );
      }
    }),
    vscode.commands.registerCommand("bugify.refreshFindings", refreshAll),
    vscode.commands.registerCommand("bugify.showRegressions", async () => {
      await refreshAll();
      await vscode.commands.executeCommand("bugifyRegressions.focus");
    }),
    vscode.commands.registerCommand("bugify.openDashboard", async () => {
      const cfg = getConfig();
      await vscode.env.openExternal(vscode.Uri.parse(cfg.dashboardUrl));
    }),
    vscode.commands.registerCommand("bugify.openFindingLocation", async (finding: BugifyFinding) => {
      const folder = vscode.workspace.workspaceFolders?.[0];
      if (!folder) return;
      const uri = vscode.Uri.file(path.join(folder.uri.fsPath, finding.file_path));
      try {
        const doc = await vscode.workspace.openTextDocument(uri);
        const editor = await vscode.window.showTextDocument(doc);
        const line = Math.max(0, finding.start_line - 1);
        const pos = new vscode.Position(line, 0);
        editor.selection = new vscode.Selection(pos, pos);
        editor.revealRange(new vscode.Range(pos, pos), vscode.TextEditorRevealType.InCenter);
      } catch {
        vscode.window.showWarningMessage(`Bugify: File '${finding.file_path}' is not available in this workspace.`);
      }
    }),
    vscode.commands.registerCommand("bugify.explainFinding", async (finding?: BugifyFinding) => {
      const target = finding || findingsProvider.items[0];
      if (!target) {
        vscode.window.showInformationMessage("Bugify: No finding selected.");
        return;
      }
      const cfg = getConfig();
      const client = new BugifyApiClient(cfg.apiUrl, cfg.apiKey);
      const panel = vscode.window.createWebviewPanel(
        "bugifyFindingDetail",
        `Finding: ${target.rule_id}`,
        vscode.ViewColumn.Beside,
        { enableScripts: false }
      );
      let explanationHtml = "<p>Loading explanation…</p>";
      try {
        const exp = await client.getFindingExplanation(target.id);
        explanationHtml = `
          <h3>Explanation (${escapeHtml(exp.status)} · ${escapeHtml(exp.model_id)})</h3>
          <p>${escapeHtml(exp.content.summary)}</p>
          ${exp.content.uncertainty ? `<p><em>${escapeHtml(exp.content.uncertainty)}</em></p>` : ""}
          ${exp.content.suggested_actions?.length ? `<h4>Suggested Actions (Review Required)</h4><ul>${exp.content.suggested_actions.map((a) => `<li>${escapeHtml(a)}</li>`).join("")}</ul>` : ""}
        `;
      } catch (err) {
        explanationHtml = `<p>Explanation unavailable: ${escapeHtml(err instanceof Error ? err.message : String(err))}</p>`;
      }
      panel.webview.html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 16px; line-height: 1.5; }
  pre { font-family: var(--vscode-editor-font-family); background: var(--vscode-textBlockQuote-background); border: 1px solid var(--vscode-panel-border); padding: 10px; overflow-x: auto; border-radius: 4px; }
  .meta { color: var(--vscode-descriptionForeground); font-size: 12px; margin-bottom: 12px; }
  .badge { display: inline-block; padding: 2px 6px; border: 1px solid var(--vscode-panel-border); border-radius: 4px; font-size: 11px; margin-right: 6px; }
</style>
</head>
<body>
  <h2>${escapeHtml(target.title)}</h2>
  <div class="meta">
    <span class="badge">${escapeHtml(target.rule_id)}</span>
    <span class="badge">${escapeHtml(target.priority)}</span>
    <span class="badge">${escapeHtml(target.evidence_basis)}</span>
    <span class="badge">${escapeHtml(target.confidence)} confidence</span>
  </div>
  <p class="meta">Location: <code>${escapeHtml(target.file_path)}:${target.start_line}-${target.end_line}</code></p>
  <p>${escapeHtml(target.description)}</p>
  <h3>Evidence</h3>
  <pre>${escapeHtml(target.evidence)}</pre>
  ${explanationHtml}
</body>
</html>`;
    })
  );
}

export function deactivate() {}
