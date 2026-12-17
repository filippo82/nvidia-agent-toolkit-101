// Preserve the browser's port, including a forwarded SSH port.
if (new URL(document.currentScript.src).pathname === "/docs/assets/viewer.js") {
  const link = document.createElement("a");
  link.className = "viewer-link";
  link.href = "/";
  link.textContent = "← Evaluation dashboard";
  document.querySelector("article")?.prepend(link);
}
