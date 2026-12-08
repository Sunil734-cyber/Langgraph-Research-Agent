const form = document.getElementById("researchForm");
const topicInput = document.getElementById("topicInput");
const providerSelect = document.getElementById("providerSelect");
const baseUrlInput = document.getElementById("baseUrlInput");
const apiKeyInput = document.getElementById("apiKeyInput");
const submitBtn = document.getElementById("submitBtn");
const healthBadge = document.getElementById("healthBadge");
const queriesBox = document.getElementById("queriesBox");
const queriesList = document.getElementById("queriesList");
const resultsGrid = document.getElementById("resultsGrid");
const reportContent = document.getElementById("reportContent");
const sourcesList = document.getElementById("sourcesList");
const sourceCount = document.getElementById("sourceCount");
const providerUsedBadge = document.getElementById("providerUsedBadge");
const errorBox = document.getElementById("errorBox");

const NODE_ORDER = ["plan_queries", "web_search", "evaluate_research", "synthesize_report"];

function escapeHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSimpleMarkdown(md) {
  const escaped = escapeHtml(md || "");
  const lines = escaped.split("\n");
  let html = "";
  let inList = false;

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    const inline = line
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(
        /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
        '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
      );

    if (/^[-*]\s+/.test(inline)) {
      if (!inList) {
        html += "<ul>";
        inList = true;
      }
      html += `<li>${inline.replace(/^[-*]\s+/, "")}</li>`;
      continue;
    }

    if (inList) {
      html += "</ul>";
      inList = false;
    }

    if (inline.startsWith("### ")) {
      html += `<h3>${inline.slice(4)}</h3>`;
    } else if (inline.startsWith("## ")) {
      html += `<h2>${inline.slice(3)}</h2>`;
    } else if (inline.startsWith("# ")) {
      html += `<h1>${inline.slice(2)}</h1>`;
    } else if (inline.startsWith("&gt; ")) {
      html += `<blockquote>${inline.slice(5)}</blockquote>`;
    } else if (inline.trim() === "") {
      html += "";
    } else {
      html += `<p>${inline}</p>`;
    }
  }

  if (inList) html += "</ul>";
  return html;
}

function resetPipeline() {
  document.querySelectorAll(".node").forEach((el) => {
    el.classList.remove("active", "done");
  });
  queriesBox.classList.add("hidden");
  queriesList.innerHTML = "";
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

function markNodeDone(nodeName) {
  const el = document.querySelector(`.node[data-node="${nodeName}"]`);
  if (el) {
    el.classList.remove("active");
    el.classList.add("done");
  }
  const idx = NODE_ORDER.indexOf(nodeName);
  if (idx >= 0 && idx + 1 < NODE_ORDER.length) {
    const nextEl = document.querySelector(`.node[data-node="${NODE_ORDER[idx + 1]}"]`);
    if (nextEl && !nextEl.classList.contains("done")) {
      nextEl.classList.add("active");
    }
  }
}

function renderSources(sources) {
  const valid = (sources || []).filter((s) => s.url);
  sourceCount.textContent = String(valid.length);
  sourcesList.innerHTML = valid
    .map(
      (s, i) => `
      <a class="source-item" href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">
        <div class="source-title">[${i + 1}] ${escapeHtml(s.title || "Untitled")}</div>
        <div class="source-url">${escapeHtml(s.url)}</div>
        <div class="source-snippet">${escapeHtml(s.snippet || "")}</div>
      </a>`
    )
    .join("");
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) throw new Error("Health check failed");
    const data = await res.json();
    const active = Object.entries(data.configured_providers || {})
      .filter(([, ok]) => ok)
      .map(([name]) => name);
    healthBadge.textContent = active.length
      ? `Backend Ready (${active.join(", ")})`
      : "Backend Ready (Demo Mode)";
    healthBadge.className = "badge badge-ok";
  } catch {
    healthBadge.textContent = "Backend Offline";
    healthBadge.className = "badge badge-muted";
  }
}

document.querySelectorAll(".chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    topicInput.value = btn.dataset.topic || "";
    topicInput.focus();
  });
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const topic = topicInput.value.trim();
  if (!topic) return;

  resetPipeline();
  resultsGrid.classList.add("hidden");
  submitBtn.disabled = true;
  submitBtn.textContent = "Researching...";

  const firstNode = document.querySelector('.node[data-node="plan_queries"]');
  if (firstNode) firstNode.classList.add("active");

  let latestSources = [];
  let latestReport = "";
  let providerUsed = "demo";

  try {
    const res = await fetch("/api/research/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic,
        provider: providerSelect.value,
        base_url: baseUrlInput.value.trim(),
        api_key: apiKeyInput.value.trim(),
      }),
    });

    if (!res.ok || !res.body) {
      throw new Error(`Request failed with status ${res.status}`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const part of parts) {
        const line = part.trim();
        if (!line.startsWith("data: ")) continue;
        const event = JSON.parse(line.slice(6));

        if (event.type === "error") {
          throw new Error(event.message || "Agent execution error");
        }

        if (event.type === "node_update") {
          markNodeDone(event.node);
          const data = event.data || {};

          if (Array.isArray(data.queries) && data.queries.length) {
            queriesBox.classList.remove("hidden");
            queriesList.innerHTML = data.queries
              .map((q) => `<span class="query-pill">${escapeHtml(q)}</span>`)
              .join("");
          }

          if (Array.isArray(data.search_results)) {
            latestSources = data.search_results;
            resultsGrid.classList.remove("hidden");
            renderSources(latestSources);
          }

          if (data.provider_used) {
            providerUsed = data.provider_used;
          }

          if (typeof data.report === "string" && data.report) {
            latestReport = data.report;
            resultsGrid.classList.remove("hidden");
            reportContent.innerHTML = renderSimpleMarkdown(latestReport);
            providerUsedBadge.textContent = `Provider: ${providerUsed}`;
          }
        }
      }
    }
  } catch (err) {
    errorBox.textContent = err.message || "Something went wrong.";
    errorBox.classList.remove("hidden");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Run Research";
  }
});

checkHealth();
