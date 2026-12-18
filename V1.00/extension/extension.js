const vscode = require("vscode");
const http = require("http");
const path = require("path");
const fs = require("fs");

const SIDECAR = "http://127.0.0.1:7865";

function activate(context) {
  const provider = new AgentViewProvider(context.extensionUri);
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider("codingAgent.sidebar", provider, {
      webviewOptions: { retainContextWhenHidden: true },
    })
  );
  context.subscriptions.push(
    vscode.commands.registerCommand("codingAgent.openSimpleBrowser", async () => {
      const url = await askUrl();
      if (url) await openSimpleBrowser(url);
    })
  );
  context.subscriptions.push(
    vscode.commands.registerCommand("codingAgent.openExternal", async () => {
      const url = await askUrl();
      if (url) await vscode.env.openExternal(vscode.Uri.parse(url));
    })
  );
}

async function askUrl() {
  const editor = vscode.window.activeTextEditor;
  let def = "http://127.0.0.1:7865/api/health";
  if (editor && editor.document.uri.scheme === "file") {
    def = fileUrl(editor.document.uri.fsPath);
  }
  return vscode.window.showInputBox({
    prompt: "URL to open",
    value: def,
  });
}

function fileUrl(fsPath) {
  let p = fsPath.replace(/\\/g, "/");
  if (!p.startsWith("/")) p = "/" + p;
  return "file://" + p.replace(/ /g, "%20");
}

async function openSimpleBrowser(url) {
  try {
    await vscode.commands.executeCommand("simpleBrowser.show", url);
  } catch (err) {
    const pick = await vscode.window.showWarningMessage(
      "Simple Browser is unavailable. Open in the system browser instead?",
      "Open externally",
      "Cancel"
    );
    if (pick === "Open externally") {
      await vscode.env.openExternal(vscode.Uri.parse(url));
    }
  }
}

class AgentViewProvider {
  constructor(extensionUri) {
    this.extensionUri = extensionUri;
    this.view = undefined;
    this.lastPatches = [];
  }

  resolveWebviewView(webviewView) {
    this.view = webviewView;
    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, "media")],
    };
    const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || "";
    webviewView.webview.html = loadSidebarHtml(this.extensionUri, folder);
    webviewView.webview.onDidReceiveMessage((msg) => this.onMessage(msg));
  }

  async onMessage(msg) {
    if (!this.view) return;
    const post = (payload) => this.view.webview.postMessage(payload);
    try {
      if (msg.type === "health") {
        const data = await api("GET", "/api/health");
        post({ type: "health", data });
        return;
      }
      if (msg.type === "plan") {
        const workspace = workspacePath(msg.workspace);
        const openFiles = vscode.window.visibleTextEditors
          .filter((e) => e.document.uri.scheme === "file")
          .map((e) => path.relative(workspace, e.document.uri.fsPath).replace(/\\/g, "/"));
        const data = await api("POST", "/api/plan", {
          workspace,
          goal: msg.goal,
          model: msg.model || null,
          open_files: openFiles,
        });
        this.lastPatches = data.patches || [];
        post({ type: "plan", data });
        return;
      }
      if (msg.type === "apply") {
        const workspace = workspacePath(msg.workspace);
        const patches = msg.patches || this.lastPatches;
        const data = await api("POST", "/api/apply", { workspace, patches });
        post({ type: "applied", data });
        vscode.window.showInformationMessage(
          `Applied ${data.written.length} file(s).`
        );
        return;
      }
      if (msg.type === "gitStatus") {
        const workspace = workspacePath(msg.workspace);
        const data = await api(
          "GET",
          "/api/git/status?workspace=" + encodeURIComponent(workspace)
        );
        post({ type: "git", data });
        return;
      }
      if (msg.type === "gitCommit") {
        const workspace = workspacePath(msg.workspace);
        const data = await api("POST", "/api/git/commit", {
          workspace,
          message: msg.message,
        });
        post({ type: "git", data });
        return;
      }
      if (msg.type === "gitPush") {
        const workspace = workspacePath(msg.workspace);
        const data = await api("POST", "/api/git/push", { workspace });
        post({ type: "git", data });
        return;
      }
      if (msg.type === "preview") {
        await openSimpleBrowser(msg.url);
        return;
      }
      if (msg.type === "external") {
        await vscode.env.openExternal(vscode.Uri.parse(msg.url));
        return;
      }
    } catch (err) {
      post({ type: "error", message: String(err.message || err) });
    }
  }
}

function workspacePath(fromUi) {
  if (fromUi && fromUi.trim()) return fromUi.trim();
  const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  if (!folder) throw new Error("Open a folder under Personal Projects.");
  return folder;
}

function api(method, pathname, body) {
  return new Promise((resolve, reject) => {
    const url = new URL(SIDECAR + pathname);
    const payload = body ? JSON.stringify(body) : null;
    const req = http.request(
      {
        hostname: url.hostname,
        port: url.port,
        path: url.pathname + url.search,
        method,
        headers: payload
          ? {
              "Content-Type": "application/json",
              "Content-Length": Buffer.byteLength(payload),
            }
          : {},
      },
      (res) => {
        let raw = "";
        res.on("data", (c) => (raw += c));
        res.on("end", () => {
          let data;
          try {
            data = raw ? JSON.parse(raw) : {};
          } catch {
            reject(new Error(raw || "Bad sidecar response"));
            return;
          }
          if (res.statusCode >= 400) {
            reject(new Error(data.detail || raw || "Sidecar error"));
            return;
          }
          resolve(data);
        });
      }
    );
    req.on("error", (e) =>
      reject(
        new Error(
          "Sidecar not running at " + SIDECAR + " — start start.bat. " + e.message
        )
      )
    );
    if (payload) req.write(payload);
    req.end();
  });
}

function loadSidebarHtml(extensionUri, workspace) {
  const file = vscode.Uri.joinPath(extensionUri, "media", "sidebar.html");
  let html = fs.readFileSync(file.fsPath, "utf8");
  return html.replace("{{WORKSPACE}}", escapeHtml(workspace || ""));
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}

function deactivate() {}

module.exports = { activate, deactivate };
