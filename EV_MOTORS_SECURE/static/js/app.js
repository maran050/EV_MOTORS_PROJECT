function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.style.borderColor = isError ? "#ef4444" : "#00d4ff";
  el.style.display = "block";
  setTimeout(() => { el.style.display = "none"; }, 3200);
}

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

async function apiPost(url, payload) {
  const headers = { "Content-Type": "application/json" };
  const csrf = getCsrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(url, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.message || "Request failed");
  }
  return data;
}

async function addToCart(productId, unitPrice, qty = 1) {
  try {
    const res = await apiPost("/api/cart/add", {
      product_id: productId,
      quantity: Number(qty),
      unit_price: Number(unitPrice),
    });
    const badge = document.getElementById("nav-cart-count");
    if (badge && res.cart_count !== undefined) badge.textContent = res.cart_count;
    showToast("Added to EV Motors Cart");
  } catch (err) {
    if (err.message.toLowerCase().includes("login") || err.message.toLowerCase().includes("auth")) {
      window.location.href = "/login";
      return;
    }
    showToast(err.message, true);
  }
}

async function toggleWishlist(productId, btn) {
  try {
    const res = await apiPost("/api/wishlist/toggle", { product_id: productId });
    if (btn) {
      btn.textContent = res.in_wishlist ? "Saved ♥" : "Wishlist ♡";
    }
    showToast(res.in_wishlist ? "Saved to Wishlist" : "Removed from Wishlist");
  } catch (err) {
    if (err.message.toLowerCase().includes("auth") || err.message.toLowerCase().includes("login")) {
      window.location.href = "/login";
      return;
    }
    showToast(err.message, true);
  }
}

function addToCompare(productId) {
  const url = new URL(window.location.origin + "/compare");
  const current = new URLSearchParams(window.location.search).get("ids") || "";
  const list = current ? current.split(",").filter(Boolean) : [];
  if (!list.includes(String(productId))) list.push(String(productId));
  url.searchParams.set("ids", list.slice(0, 3).join(","));
  window.location.href = url.toString();
}
