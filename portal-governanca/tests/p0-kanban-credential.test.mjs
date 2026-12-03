import {createHash, randomBytes} from "node:crypto";
import {EventEmitter} from "node:events";
import {describe, expect, test} from "vitest";
import {createKanbanMcpHandler, parseKanbanGrants} from "../server/kanban-mcp.mjs";

function invokeHandler(handler, {method = "POST", headers = {}, body = {}} = {}) {
  return new Promise((resolve) => {
    const req = new EventEmitter();
    req.method = method;
    req.headers = headers;
    let statusCode = 200;
    let responseHeaders = {};
    const chunks = [];
    const res = {
      writeHead(code, hdrs = {}) {
        statusCode = code;
        responseHeaders = hdrs;
      },
      end(chunk) {
        if (chunk) chunks.push(Buffer.from(chunk));
        resolve({
          status: statusCode,
          headers: responseHeaders,
          body: chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf8")) : null,
        });
      },
    };
    handler(req, res);
    setImmediate(() => {
      if (body !== null) {
        req.emit("data", Buffer.from(JSON.stringify(body), "utf8"));
      }
      req.emit("end");
    });
  });
}

describe("P0 Kanban MCP hash-only grant and scope enforcement", () => {
  test("authenticates 64-hex CSPRNG bearer via SHA-256 hash-only grant, enforces scope, and denies on revocation/expiry", async () => {
    const rawBearer = randomBytes(32).toString("hex");
    const tokenHash = createHash("sha256").update(rawBearer, "ascii").digest("hex");
    let nowMs = 1_700_000_000_000;
    let activeGrants = parseKanbanGrants(JSON.stringify({
      version: 1,
      grants: [{
        actor: "homologacao-17",
        projectId: "poc-kanban-mcp-001",
        repository: "mmcromero/poc-kanban-mcp-001",
        repositoryId: "R_kgDOWD-y9Q",
        operations: ["discover", "get_board", "get_card", "verify"],
        tokenHash,
        expiresAt: nowMs + 900_000,
      }],
    }));

    expect(JSON.stringify(activeGrants)).not.toContain(rawBearer);

    const handler = createKanbanMcpHandler({
      domain: {
        async dispatch(scope, op) {
          expect(scope.actor).toBe("homologacao-17");
          expect(scope.repositoryId).toBe("R_kgDOWD-y9Q");
          return {status: "confirmed", operation: op};
        },
      },
      loadGrants: async () => activeGrants,
      readJson: async (req) => new Promise((resolve) => {
        const buf = [];
        req.on("data", (c) => buf.push(c));
        req.on("end", () => resolve(JSON.parse(Buffer.concat(buf).toString("utf8"))));
      }),
      sendJson: (res, status, value, headers = {}) => {
        res.writeHead(status, {"Content-Type": "application/json", ...headers});
        res.end(JSON.stringify(value));
      },
      now: () => nowMs,
    });

    // 1. Wrong bearer denied (401)
    const badBearer = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${"0".repeat(64)}`},
      body: {jsonrpc: "2.0", id: 1, method: "initialize", params: {protocolVersion: "2025-11-25"}},
    });
    expect(badBearer.status).toBe(401);

    // 2. Origin header denied (403)
    const withOrigin = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, origin: "https://evil.example"},
      body: {jsonrpc: "2.0", id: 1, method: "initialize", params: {protocolVersion: "2025-11-25"}},
    });
    expect(withOrigin.status).toBe(403);

    // 3. Valid initialize + initialized + tools/list + authorized tool call
    const init = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`},
      body: {jsonrpc: "2.0", id: 1, method: "initialize", params: {protocolVersion: "2025-11-25"}},
    });
    expect(init.status).toBe(200);
    const sid = init.headers["Mcp-Session-Id"];
    expect(sid).toBeTruthy();

    const notif = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", method: "notifications/initialized"},
    });
    expect(notif.status).toBe(202);

    const list = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", id: 2, method: "tools/list", params: {}},
    });
    expect(list.body.result.tools.map((t) => t.name)).toEqual([
      "kanban_discover", "kanban_get_board", "kanban_get_card", "kanban_verify",
    ]);

    const okCall = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", id: 3, method: "tools/call", params: {name: "kanban_discover", arguments: {}}},
    });
    expect(okCall.status).toBe(200);
    expect(okCall.body.result.isError).toBe(false);

    // 4. Out-of-scope mutation denied (-32602)
    const deniedOp = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", id: 4, method: "tools/call", params: {name: "kanban_create_draft", arguments: {operationId: "op12345678", title: "x", body: "y", columnId: "c1"}}},
    });
    expect(deniedOp.body.error.code).toBe(-32602);

    // 5. Expiry denies open session immediately
    nowMs += 900_001;
    const expired = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", id: 5, method: "tools/call", params: {name: "kanban_discover", arguments: {}}},
    });
    expect(expired.status).toBe(401);

    // 6. Revocation (grant removed) denies immediately
    nowMs -= 900_000;
    activeGrants = [];
    const revoked = await invokeHandler(handler, {
      headers: {authorization: `Bearer ${rawBearer}`, "mcp-session-id": sid, "mcp-protocol-version": "2025-11-25"},
      body: {jsonrpc: "2.0", id: 6, method: "tools/call", params: {name: "kanban_discover", arguments: {}}},
    });
    expect(revoked.status).toBe(401);
  });
});
