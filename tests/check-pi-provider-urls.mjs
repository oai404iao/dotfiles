import assert from "node:assert/strict";
import { existsSync, readFileSync, realpathSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

function resolvePiEntry(binPath) {
	const resolved = realpathSync(binPath);
	const agentDir = dirname(dirname(resolved));
	const versionFile = join(agentDir, "install/current-version");
	if (existsSync(versionFile)) {
		const version = readFileSync(versionFile, "utf8").trim();
		const releaseBin = join(agentDir, "install/releases", version, "node_modules/.bin/pi");
		if (existsSync(releaseBin)) return realpathSync(releaseBin);
	}
	return resolved;
}

const piUrl = pathToFileURL(resolvePiEntry(process.argv[2])).href;
const piDist = dirname(fileURLToPath(import.meta.resolve("@earendil-works/pi-coding-agent", piUrl)));
const { ModelConfig } = await import(pathToFileURL(join(piDist, "core/model-config.js")));
const { composeModelProvider } = await import(pathToFileURL(join(piDist, "core/provider-composer.js")));
const { anthropicProvider } = await import(import.meta.resolve("@earendil-works/pi-ai/providers/anthropic", piUrl));
const { googleProvider } = await import(import.meta.resolve("@earendil-works/pi-ai/providers/google", piUrl));
const { openaiProvider } = await import(import.meta.resolve("@earendil-works/pi-ai/providers/openai", piUrl));
const repo = fileURLToPath(new URL("../", import.meta.url));
const config = await ModelConfig.load(join(repo, "dot_config/private_pi/agent/private_models.json"));
assert.equal(config.getError(), undefined);

const originalFetch = globalThis.fetch;
try {
	for (const [id, base, modelId, api, expectedUrl, keyHeader] of [
		["anthropic", anthropicProvider(), "claude-opus-5-5", "anthropic-messages",
			"https://api.commandcode.ai/provider/v1/messages?beta=true", "x-api-key"],
		["google", googleProvider(), "gemini-4-argon", "google-generative-ai",
			"https://www.zzshu.cc/v1beta/models/gemini-4-argon:streamGenerateContent?alt=sse", "x-goog-api-key"],
		["openai", openaiProvider(), "gpt-6.3-astra", "openai-responses",
			"https://api.spiredive.com/v1/responses", "authorization"],
	]) {
		const provider = composeModelProvider(id, base, config, undefined);
		const model = provider.getModels().find((entry) => entry.id === modelId);
		assert.ok(model, `${id}/${modelId} missing`);
		assert.equal(model.api, api);
		if (id === "openai") {
			const native = base.getModels().find((entry) => entry.id === modelId);
			assert.ok(native, "GPT-6.3 Astra requires the Pi 1.10.0 or newer catalog");
			assert.equal(model.contextWindow, 350000);
			assert.equal(model.maxTokens, 128000);
			assert.deepEqual(model.thinkingLevelMap, native.thinkingLevelMap);
			assert.deepEqual(model.cost, native.cost);
			assert.deepEqual(model.compat, native.compat);
			assert.deepEqual(model.inputLimits, native.inputLimits);
		}
		const requests = [];
		const apiKey = "synthetic-provider-key";
		globalThis.fetch = async (input, options) => {
			requests.push(new Request(input, options));
			return new Response(JSON.stringify({
				type: "error", error: { type: "invalid_request_error", message: "synthetic transport capture" },
			}), { status: 400, headers: { "content-type": "application/json" } });
		};
		const result = await provider.streamSimple(model, {
			messages: [{ role: "user", content: [{ type: "text", text: "Offline URL check" }], timestamp: 0 }],
		}, { apiKey, env: {}, maxRetries: 0, ...(id === "openai" && { reasoning: "high" }) }).result();
		assert.equal(requests.length, 1, result.errorMessage);
		const [request] = requests;
		assert.equal(request.url, expectedUrl);
		assert.equal(request.method, "POST");
		assert.equal(request.headers.get(keyHeader), id === "openai" ? `Bearer ${apiKey}` : apiKey);
		if (id !== "google") {
			const payload = await request.json();
			assert.equal(payload.model, modelId);
			if (id === "openai") {
				// Native Astra keeps the cache prefix stable and sends effort changes in input.
				assert.equal(payload.reasoning.effort, "medium");
				assert.deepEqual(payload.input.at(-1), { type: "configuration_update", reasoning: { effort: "high" } });
			}
		}
		assert.equal(result.stopReason, "error");
		assert.match(result.errorMessage, /synthetic transport capture/);
	}
} finally {
	globalThis.fetch = originalFetch;
}
console.log("Pi provider URL checks passed (synthetic key, mocked transport)");
