// ECI Analyzer site — shared helpers + dark mode.

const PARTY_COLOR_MAP = {
  "TMC":     "#0d7a3f",
  "BJP":     "#ff8c00",
  "INC":     "#19aaed",
  "CPI(M)":  "#c01818",
  "CPM":     "#c01818",
  "CPI":     "#a01818",
  "LeftFront": "#c01818",
  "ISF":     "#0c4f80",
  "GJM":     "#7e3c14",
  "AIMIM":   "#0c8e5e",
  "SP":      "#cc0000",
  "BSP":     "#1f4080",
  "AAP":     "#019734",
  "AIADMK":  "#199933",
  "DMK":     "#cc1f00",
  "BJD":     "#1c8043",
  "BRS":     "#e91e63",
  "YSRCP":   "#3a78bf",
  "TDP":     "#ffd700",
  "JDU":     "#1c5d92",
  "RJD":     "#23733c",
  "JMM":     "#23733c",
  "SAD":     "#0c4f80",
  "RJP":     "#9b51e0",
  "IND":     "#7d7d7d",
  "Independent": "#7d7d7d",
  "NOTA":    "#444444",
};

const FALLBACK_COLORS = [
  "#9b51e0", "#e07b00", "#0a8b7e", "#b03c5b", "#5a4fcf",
  "#7c8c1f", "#c44569", "#218e7c", "#9d6f3f", "#5d6d7e",
];
let _fallbackIdx = 0;
const _autoAssigned = {};

function partyColor(party) {
  if (!party) return "#999";
  if (PARTY_COLOR_MAP[party]) return PARTY_COLOR_MAP[party];
  if (_autoAssigned[party]) return _autoAssigned[party];
  const c = FALLBACK_COLORS[_fallbackIdx % FALLBACK_COLORS.length];
  _autoAssigned[party] = c;
  _fallbackIdx++;
  return c;
}

function fmtNum(n, decimals = 0) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return Number(n).toLocaleString("en-IN", {
    maximumFractionDigits: decimals, minimumFractionDigits: decimals,
  });
}
function fmtPct(n, decimals = 1) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return Number(n).toFixed(decimals) + "%";
}

// Theme-aware Chart.js defaults
function chartDefaults() {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  const textColor = isDark ? "#a8a8a0" : "#5a5a55";
  const gridColor = isDark ? "#2e2e2a" : "#e5e2d5";
  const tooltipBg = isDark ? "rgba(20,20,20,0.95)" : "rgba(10,10,10,0.95)";

  return {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        position: "bottom",
        labels: {
          font: { size: 12, weight: "500" },
          padding: 14,
          usePointStyle: true,
          color: textColor,
        },
      },
      tooltip: {
        backgroundColor: tooltipBg,
        padding: 12,
        cornerRadius: 6,
        titleFont: { size: 13, weight: "600" },
        bodyFont: { size: 13 },
        displayColors: true,
        boxPadding: 4,
      },
    },
    scales: {
      x: {
        grid: { display: false, color: gridColor },
        ticks: { font: { size: 12 }, color: textColor },
        border: { color: gridColor },
      },
      y: {
        grid: { color: gridColor, drawBorder: false },
        ticks: { font: { size: 12 }, color: textColor },
        border: { display: false },
      },
    },
  };
}

function partyPill(party) {
  const color = partyColor(party);
  return `<span class="party-pill" style="background:${color}">${party}</span>`;
}

// ---------- Dark mode toggle ----------
function getStoredTheme() {
  try { return localStorage.getItem("eci_theme"); } catch (e) { return null; }
}
function storeTheme(t) {
  try { localStorage.setItem("eci_theme", t); } catch (e) {}
}
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  const btn = document.querySelector(".theme-toggle");
  if (btn) btn.textContent = theme === "dark" ? "☀" : "☾";
}
function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme") || "light";
  const next = cur === "dark" ? "light" : "dark";
  applyTheme(next);
  storeTheme(next);
  // Re-render any charts to pick up new colors
  if (window.Chart) {
    Object.values(Chart.instances || {}).forEach((c) => {
      try { c.update(); } catch (e) {}
    });
  }
}

// Apply theme as early as possible to avoid flash
(function() {
  const stored = getStoredTheme();
  const prefersDark = window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme = stored || (prefersDark ? "dark" : "light");
  document.documentElement.setAttribute("data-theme", theme);
})();

document.addEventListener("DOMContentLoaded", () => {
  // Set toggle button icon based on current theme
  const t = document.documentElement.getAttribute("data-theme") || "light";
  applyTheme(t);

  // Active link highlighting
  const path = window.location.pathname.split("/").pop() || "index.html";
  document.querySelectorAll("nav.site-nav a").forEach((a) => {
    if (a.getAttribute("href") === path ||
        (path === "" && a.getAttribute("href") === "index.html")) {
      a.classList.add("active");
    }
  });

  // Wire up theme toggle button
  const btn = document.querySelector(".theme-toggle");
  if (btn) btn.addEventListener("click", toggleTheme);
});
