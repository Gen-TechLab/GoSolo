(() => {
  const widget = document.getElementById("doradca");
  if (!widget) return;

  const panel = widget.querySelector(".assistant-panel");
  const launcher = widget.querySelector("summary");
  const grip = widget.querySelector(".assistant-grip");
  const log = widget.querySelector(".assistant-log");
  const move = widget.querySelector("[data-move-assistant]");
  const close = widget.querySelector("[data-close-assistant]");
  const form = widget.querySelector(".assistant-form");
  let drag = null;
  move.hidden = false;
  close.hidden = false;

  function position(x, y) {
    const gap = 12;
    const left = Math.max(gap, Math.min(x, window.innerWidth - panel.offsetWidth - gap));
    const top = Math.max(gap, Math.min(y, window.innerHeight - panel.offsetHeight - gap));
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
    panel.style.right = "auto";
    panel.style.bottom = "auto";
  }

  function closePanel() {
    widget.open = false;
    launcher.focus();
  }

  close.addEventListener("click", closePanel);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && widget.open) closePanel();
  });
  widget.addEventListener("toggle", () => {
    if (!widget.open) return;
    if (panel.style.left) {
      const bounds = panel.getBoundingClientRect();
      position(bounds.left, bounds.top);
    }
    if (document.activeElement === launcher) {
      (form?.elements.preferences || close).focus();
    }
  });
  move.addEventListener("click", () => {
    const bounds = panel.getBoundingClientRect();
    const isLeft = bounds.left + bounds.width / 2 < window.innerWidth / 2;
    position(isLeft ? window.innerWidth - bounds.width - 12 : 12, bounds.top);
  });

  grip.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || !event.isPrimary) return;
    const bounds = panel.getBoundingClientRect();
    drag = { id: event.pointerId, x: event.clientX - bounds.left, y: event.clientY - bounds.top };
    grip.setPointerCapture(event.pointerId);
  });
  grip.addEventListener("pointermove", (event) => {
    if (drag?.id === event.pointerId) position(event.clientX - drag.x, event.clientY - drag.y);
  });
  grip.addEventListener("lostpointercapture", () => { drag = null; });
  window.addEventListener("resize", () => {
    if (!widget.open || !panel.style.left) return;
    const bounds = panel.getBoundingClientRect();
    position(bounds.left, bounds.top);
  });

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const send = form.querySelector("button");
    if (send.disabled) return;
    const input = form.elements.preferences;
    const body = new URLSearchParams(new FormData(form));
    send.disabled = true;
    const pending = document.createElement("p");
    pending.className = "assistant-bubble muted";
    pending.textContent = "Szukam pasujących wycieczek…";
    log.append(pending);
    log.scrollTop = log.scrollHeight;
    try {
      const response = await fetch(form.action, { method: "POST", body });
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const answer = page.querySelector("[data-advisor-response]");
      if (!answer?.children.length) throw new Error("Missing advisor response");
      pending.replaceWith(answer);
      if (response.ok && input.value === body.get("preferences")) input.value = "";
    } catch {
      pending.textContent = "Nie udało się połączyć z doradcą. Spróbuj ponownie.";
    } finally {
      send.disabled = false;
      log.scrollTop = log.scrollHeight;
    }
  });
})();
