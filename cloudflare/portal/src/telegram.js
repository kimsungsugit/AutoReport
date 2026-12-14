export async function telegramCall(env, method, body) {
  if (!env.TELEGRAM_BOT_TOKEN) return { ok: false, description: "no bot token" };
  const response = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  try {
    return await response.json();
  } catch {
    return { ok: false, description: `HTTP ${response.status}` };
  }
}

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

export function changeDetail(change) {
  if (change.kind === "suggestion") {
    const parts = [change.label || "제안"];
    if (change.issue_key && change.issue_key !== "NEW") parts.push(change.issue_key);
    if (change.start_date || change.end_date) parts.push(`${change.start_date || "?"}~${change.end_date || "?"}`);
    if (change.project) parts.push(change.project);
    if (!change.approvable) parts.push("PC에서 보완 필요");
    return parts.join(", ");
  }
  if (change.type === "complete") return "완료 처리";
  const from = change.current_end || "?";
  return `마감 ${from} → ${change.end_date}`;
}

const VIA_LABEL = { portal: "포털", act: "알림 버튼", telegram: "텔레그램", pc: "PC 허브" };

export function changeMessage(change) {
  const title = change.kind === "suggestion" ? "Jira 작업 제안" : "Jira 변경 승인 요청";
  const head = `<b>${title}</b>\n<code>${escapeHtml(change.issue_key)}</code> ${escapeHtml(change.summary)}\n${escapeHtml(changeDetail(change))}`;
  if (change.status === "pending") return head;
  const via = VIA_LABEL[change.decided_via] || change.decided_via || "";
  if (change.result === "applied") return `${head}\n\n✅ 승인 · Jira 반영 완료 (${via})`;
  if (change.result === "failed") return `${head}\n\n⚠️ 승인했지만 Jira 반영 실패: ${escapeHtml(change.result_error || "")}`;
  if (change.status === "approved") return `${head}\n\n✅ 승인됨 (${via}) · PC가 Jira에 반영하는 중`;
  if (change.status === "rejected") return `${head}\n\n❌ 거절됨 (${via})`;
  if (change.status === "withdrawn") return `${head}\n\n↩️ PC에서 처리됐거나 요청이 사라짐`;
  return `${head}\n\n${escapeHtml(change.status)}`;
}

export function changeKeyboard(change, portalLink) {
  const rows = [];
  if (change.status === "pending") {
    const row = [];
    if (change.approvable !== 0) row.push({ text: "✅ 승인", callback_data: `a:${change.id}` });
    row.push({ text: "❌ 거절", callback_data: `r:${change.id}` });
    rows.push(row);
  }
  if (portalLink) rows.push([{ text: "포털 열기", url: portalLink }]);
  return { inline_keyboard: rows };
}
