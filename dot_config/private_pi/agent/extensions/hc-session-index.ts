import { execFile } from "node:child_process";
import { appendFile, mkdir } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { promisify } from "node:util";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const execFileAsync = promisify(execFile);
const INDEX_PATH = join(homedir(), ".local/state/hc-bot/session-index.jsonl");

async function queryHcTerminal(terminalId: string): Promise<Record<string, unknown>> {
	try {
		const { stdout } = await execFileAsync("hc", ["get", terminalId, "--json"], { timeout: 2000 });
		if (stdout.trim()) {
			return JSON.parse(stdout) as Record<string, unknown>;
		}
	} catch {
		// Never block pi startup if hc is unreachable.
	}
	return {};
}

export default function hcSessionIndex(pi: ExtensionAPI) {
	pi.on("session_start", async (_event, ctx) => {
		const terminalId = process.env.HC_TERMINAL_ID?.trim();
		if (!terminalId) return;

		const sessionId = ctx.sessionManager?.getSessionId?.()?.trim();
		if (!sessionId) return;

		const term = await queryHcTerminal(terminalId);
		const model = ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : "";
		const record = {
			ts: new Date().toISOString(),
			terminal: terminalId,
			role: typeof term.template === "string" ? term.template : "",
			name: typeof term.name === "string" ? term.name : "",
			parent: typeof term.parent === "string" ? term.parent : "",
			harness: "pi",
			cwd: typeof term.cwd === "string" && term.cwd ? term.cwd : ctx.cwd,
			session_id: sessionId,
			model,
		};

		try {
			await mkdir(dirname(INDEX_PATH), { recursive: true });
			await appendFile(INDEX_PATH, `${JSON.stringify(record)}\n`, "utf8");
		} catch {
			// Best-effort telemetry; never interrupt session startup.
		}
	});
}
