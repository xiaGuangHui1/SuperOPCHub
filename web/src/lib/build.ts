// 建站陪跑的 API 客户端。
// 写法跟随 lib/api.ts：每个函数自己判 !response.ok 抛错，不引入统一封装。
// 本地自用、无登录，故不带 auth header（与 submitRecord 一致）。

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface BuildPitfall {
  pit: string;
  cause?: string;
  fix?: string;
  detail?: string;
}

export interface BuildNeeds {
  accounts?: string[];
  id_required?: string[];
  cost?: string;
  time?: string;
  prereq?: string[];
}

export interface BuildSource {
  file: string;
  section?: string;
  copied_on: string;
}

export interface BuildStep {
  id: string;
  order: number;
  title: string;
  goal: string;
  why?: string;
  what_to_do: string[];
  pitfalls: BuildPitfall[];
  done_when: string[];
  needs?: BuildNeeds;
  source: BuildSource;
}

export interface BuildStepsDoc {
  _meta: Record<string, unknown>;
  steps: BuildStep[];
}

export interface BuildChatMessage {
  role: "user" | "assistant";
  content: string;
}

export async function fetchBuildSteps(): Promise<BuildStepsDoc> {
  const response = await fetch(`${API_BASE}/api/build/steps`);
  if (!response.ok) {
    throw new Error(`API error ${response.status}: ${await response.text()}`);
  }
  return response.json();
}

export async function sendBuildChat(
  stepId: string,
  messages: BuildChatMessage[],
): Promise<{ session_id: string; step_id: string; assistant_message: string }> {
  const response = await fetch(`${API_BASE}/api/build/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: `build_${stepId}`,
      step_id: stepId,
      messages,
    }),
  });
  if (!response.ok) {
    throw new Error(`API error ${response.status}: ${await response.text()}`);
  }
  return response.json();
}
