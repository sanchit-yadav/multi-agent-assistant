import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, approveAction, streamChat } from "@/lib/api";
import type { StreamEventPayload } from "@/lib/types";

describe("API & SSE client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends Idempotency-Key on approveAction and returns parsed response", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          id: "act-1",
          session_id: "s-1",
          agent: "email",
          action_type: "send_email",
          payload: {},
          preview: "Preview",
          status: "executed",
          result_text: "[DEMO] Approved",
          request_id: "req-1",
          client_ip: "127.0.0.0",
          created_at: "",
          expires_at: "",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", mockFetch);

    const result = await approveAction("tok-1", "act-1");
    expect(result.status).toBe("executed");
    const headers = mockFetch.mock.calls[0][1].headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer tok-1");
    expect(headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("raises ApiClientError on 429 cap exhaustion", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Daily LLM call cap reached" }), {
          status: 429,
          headers: { "Content-Type": "application/json" },
        })
      )
    );
    await expect(approveAction("tok-1", "act-2")).rejects.toBeInstanceOf(ApiClientError);
  });

  it("parses chunked SSE events from /chat/stream", async () => {
    const encoder = new TextEncoder();
    const chunks = [
      encoder.encode('data: {"type":"routing"}\n\n'),
      encoder.encode('data: {"type":"token","to'),
      encoder.encode('ken":"Hello "}\n\ndata: {"type":"done","provider":"groq","latency_ms":14}\n\n'),
    ];
    let idx = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        if (idx < chunks.length) {
          controller.enqueue(chunks[idx++]);
        } else {
          controller.close();
        }
      },
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(stream, { status: 200 }))
    );

    const events: StreamEventPayload[] = [];
    await streamChat({
      token: "tok-1",
      message: "Hi",
      sessionId: "s-1",
      agentMode: "auto",
      timezone: "UTC",
      onEvent: (ev) => events.push(ev),
    });

    expect(events.map((e) => e.type)).toEqual(["routing", "token", "done"]);
    expect(events[1].token).toBe("Hello ");
  });
});
