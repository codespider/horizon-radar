// Sends a rating with the SHA-256 of its body. CloudFront Origin Access Control signs
// requests to the Lambda URL, and for a POST it needs that hash from the client, which
// a plain HTML form cannot send.
document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("form.rate")) return;
  event.preventDefault();

  // Exactly the bytes that are hashed are the bytes that are sent.
  const body = new URLSearchParams(new FormData(form, event.submitter)).toString();
  try {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(body));
    const hash = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
    const response = await fetch(form.action, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        "x-amz-content-sha256": hash,
      },
      body,
      redirect: "manual", // success is a redirect; the reload below shows the result
    });
    if (response.type !== "opaqueredirect") throw new Error(`HTTP ${response.status}`);
    location.reload();
  } catch (error) {
    alert(`Rating not saved (${error.message}).`);
  }
});
