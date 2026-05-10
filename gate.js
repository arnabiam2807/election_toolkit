// Two-tier password gate. NOT cryptographically secure — a determined user
// can read this file and bypass the check. This is a soft access control
// suitable for "casual viewers see overview, you can share a password to
// unlock detail pages" — NOT for protecting genuinely sensitive data.
//
// To set/change the password, edit PASSWORD_HASH below to match a SHA-256
// hash of your chosen password.
//
// To bypass for development, set localStorage 'eci_unlocked' = 'yes'.

(function() {
  // SHA-256 of the password "demo2026" (change this for production).
  // To compute: echo -n "your-password" | shasum -a 256
  const PASSWORD_HASH = "PLACEHOLDER_HASH_REPLACE_AT_BUILD_TIME";

  async function sha256Hex(s) {
    const buf = new TextEncoder().encode(s);
    const hash = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(hash))
      .map(b => b.toString(16).padStart(2, "0")).join("");
  }

  function isUnlocked() {
    try {
      return localStorage.getItem("eci_unlocked") === "yes";
    } catch (e) { return false; }
  }

  function setUnlocked() {
    try { localStorage.setItem("eci_unlocked", "yes"); } catch (e) {}
  }

  function showGate() {
    const main = document.querySelector("main.page");
    if (!main) return;
    main.innerHTML = `
      <div class="gate-screen">
        <h2>🔒 Detailed analysis is password-protected</h2>
        <p class="lead">This page contains in-depth analysis (demographics,
        SIR impact, survey deep-dive, drill-downs).
        Public visitors can browse the
        <a href="index.html">Overview</a>, <a href="seats.html">Seats</a>,
        <a href="parties.html">Parties</a>, and <a href="findings.html">Findings</a>
        pages without a password.</p>
        <form id="gate-form">
          <input type="password" id="gate-pw" placeholder="Enter password to unlock"
                 autocomplete="off" autofocus>
          <button type="submit">Unlock</button>
        </form>
        <p id="gate-error" class="muted" style="color: var(--accent); display: none;">
          Incorrect password.
        </p>
        <p class="subtle" style="margin-top: 32px;">
          Note: this is a soft access gate suitable for limiting casual access.
          It is not a substitute for proper authentication.
        </p>
      </div>`;

    document.getElementById("gate-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const pw = document.getElementById("gate-pw").value;
      const hash = await sha256Hex(pw);
      if (hash === PASSWORD_HASH) {
        setUnlocked();
        location.reload();
      } else {
        document.getElementById("gate-error").style.display = "block";
      }
    });
  }

  // Determine whether THIS page is gated.
  // Convention: detail pages are anything NOT in the public list below.
  const PUBLIC_PAGES = new Set([
    "index.html", "seats.html", "parties.html", "findings.html", "news.html", "",
  ]);

  const path = window.location.pathname.split("/").pop();
  const isGated = !PUBLIC_PAGES.has(path);

  if (isGated && !isUnlocked()) {
    // Defer until DOM ready
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", showGate);
    } else {
      showGate();
    }
  }
})();
