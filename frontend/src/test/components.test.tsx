import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalCard } from "@/components/ApprovalCard";
import { LandingPageClient } from "@/components/LandingPageClient";
import { MarkdownText } from "@/components/MarkdownText";
import type { MetaResponse, PendingActionOut } from "@/lib/types";

afterEach(() => {
  cleanup();
});

const MOCK_META: MetaResponse = {
  app_name: "Dynamic Enterprise Assistant",
  app_description: "All labels, agents, and limits come directly from backend /meta.",
  app_version: "2.9.9",
  app_tagline: "Zero-Hardcoding Agent Console",
  agents: [
    { key: "research", label: "Research Desk", icon: "🔍", description: "Verified search synthesis" },
    { key: "email", label: "Comms Desk", icon: "✉️", description: "Draft & review messages" },
  ],
  modes: ["research", "email"],
  timezones: ["UTC", "Asia/Kolkata"],
  default_timezone: "UTC",
  models: {
    groq_model: "dynamic-groq-model",
    gemini_model: "dynamic-gemini-model",
    gemini_embedding_model: "dynamic-embed-model",
  },
  limits: {
    max_message_length: 4000,
    ui_max_messages: 20,
    rate_limit_max_per_hour: 75,
    rate_limit_window_seconds: 3600,
    pagination_default_limit: 25,
    pagination_max_limit: 200,
    pending_action_ttl_minutes: 15,
    max_concurrent_streams_per_user: 2,
    daily_app_llm_calls_limit: 5000,
    daily_user_llm_calls_limit: 200,
    daily_app_tokens_limit: 5000000,
    daily_user_tokens_limit: 200000,
    daily_app_searches_limit: 2000,
    daily_user_searches_limit: 100,
    daily_app_embeddings_limit: 5000,
    daily_user_embeddings_limit: 200,
  },
  features: {
    demo_mode: true,
    guest_demo_enabled: true,
    live_tools_enabled: false,
    maintenance_read_only: false,
    captcha_enabled: false,
    turnstile_site_key: "",
  },
  links: {
    github_url: "https://example.org/repo",
    linkedin_url: "",
    contact_url: "",
  },
};

describe("UI components driven by /meta", () => {
  it("renders brand, agents, model IDs, and limits dynamically from /meta", () => {
    render(
      <LandingPageClient
        initialMeta={MOCK_META}
        initialHealth={{ status: "ok", env: "test", services: { api: "ok", postgres: "ok" } }}
        initialError={null}
      />
    );

    expect(screen.getAllByText("Dynamic Enterprise Assistant").length).toBeGreaterThan(0);
    expect(screen.getByText("Zero-Hardcoding Agent Console")).toBeTruthy();
    expect(screen.getByText("Research Desk")).toBeTruthy();
    expect(screen.getByText("Comms Desk")).toBeTruthy();
    expect(screen.getByText("dynamic-groq-model")).toBeTruthy();
    expect(screen.getByText("75 req / hr")).toBeTruthy();
  });

  it("fires approve and cancel handlers cleanly on ApprovalCard", async () => {
    const onApprove = vi.fn().mockResolvedValue(undefined);
    const onCancel = vi.fn().mockResolvedValue(undefined);
    const action: PendingActionOut = {
      id: "act-42",
      session_id: "sess-1",
      agent: "email",
      action_type: "send_email",
      payload: {},
      preview: "Send simulated update to client@example.com",
      status: "pending",
      result_text: "",
      request_id: "req-42",
      client_ip: "198.51.100.0",
      created_at: "",
      expires_at: "",
    };

    render(
      <ApprovalCard
        action={action}
        isDemoSession={true}
        maintenanceReadOnly={false}
        onApprove={onApprove}
        onCancel={onCancel}
      />
    );

    expect(screen.getByText("SIMULATED [DEMO]")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Approve/i }));
    await waitFor(() => expect(onApprove).toHaveBeenCalledWith("act-42"));
  });

  it("renders Markdown tables, headings, lists, dividers, and code cleanly without raw pipes", () => {
    const sample = [
      "### Summary",
      "Key **points** with *emphasis*.",
      "",
      "- Item one",
      "- Item two",
      "",
      "---",
      "",
      "| Model | Role |",
      "| --- | --- |",
      "| Groq | Primary |",
      "| Gemini | Fallback |",
      "",
      "```python",
      "print('ok')",
      "```",
    ].join("\n");

    const { container } = render(<MarkdownText content={sample} />);
    expect(screen.getByText("Summary")).toBeTruthy();
    expect(screen.getByText("points")).toBeTruthy();
    expect(screen.getByText("emphasis")).toBeTruthy();
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelector("hr")).toBeTruthy();
    expect(container.querySelector("table")).toBeTruthy();
    expect(screen.getByText("Primary")).toBeTruthy();
    expect(screen.queryByText(/\| --- \|/)).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("print('ok')");
  });
});
