// RecipeBox web page. All user data is put into the page with textContent.
"use strict";

(function () {
  const TOKEN = document.querySelector('meta[name="token"]').getAttribute("content");
  const $ = (id) => document.getElementById(id);

  const state = {
    recipes: [],      // from GET /api/recipes
    selected: null,   // selected recipe name
    picks: [],        // shopping list picks: {name, people}
  };

  // ------------------------------------------------------------ API
  async function api(method, url, body) {
    const opts = { method, headers: {} };
    if (method === "POST") {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-Token"] = TOKEN;
      opts.body = JSON.stringify(body || {});
    }
    let res;
    try {
      res = await fetch(url, opts);
    } catch (e) {
      throw new Error("Cannot reach the RecipeBox server. Is it still running?");
    }
    let data = null;
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) {
      const msg = data && data.error ? data.error : "Request failed (" + res.status + ")";
      throw new Error(capitalize(msg));
    }
    return data;
  }

  function qs(params) {
    const sp = new URLSearchParams();
    for (const [k, v] of params) sp.append(k, v);
    return sp.toString();
  }

  function capitalize(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }

  // ------------------------------------------------------------ messages
  let msgTimer = null;
  function showMessage(text, ok) {
    $("message-text").textContent = text;
    $("message").classList.toggle("ok", !!ok);
    $("message").hidden = false;
    clearTimeout(msgTimer);
    if (ok) msgTimer = setTimeout(hideMessage, 3000);
  }
  function hideMessage() { $("message").hidden = true; }
  function showError(err) { showMessage(err.message || String(err), false); }

  // ------------------------------------------------------------ helpers
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }
  function findRecipe(name) {
    const key = (name || "").trim().toLowerCase();
    return state.recipes.find((r) => r.name.trim().toLowerCase() === key) || null;
  }
  function fillList(ul, lines, checkable) {
    ul.replaceChildren();
    for (const line of lines) {
      const li = el("li");
      if (checkable) {
        const label = el("label");
        const box = el("input");
        box.type = "checkbox";
        label.append(box, el("span", "", line));
        li.append(label);
      } else {
        li.textContent = line;
      }
      ul.append(li);
    }
  }

  // ------------------------------------------------------------ recipes list
  async function loadRecipes() {
    const data = await api("GET", "/api/recipes");
    state.recipes = data.recipes;
    renderList();
    renderShopSelect();
    if (state.selected && !findRecipe(state.selected)) state.selected = null;
    renderDetail();
  }

  function renderList() {
    const ul = $("recipe-list");
    ul.replaceChildren();
    $("recipe-count").textContent = String(state.recipes.length);
    $("empty-list").hidden = state.recipes.length > 0;
    for (const r of state.recipes) {
      const li = el("li");
      const btn = el("button");
      btn.type = "button";
      if (state.selected && findRecipe(state.selected) === r) btn.classList.add("active");
      btn.append(
        el("span", "r-name", r.name),
        el("span", "r-meta", plural(r.servings, "serving") + " · " + plural(r.ingredients.length, "ingredient"))
      );
      btn.addEventListener("click", () => selectRecipe(r.name));
      li.append(btn);
      ul.append(li);
    }
  }

  // ------------------------------------------------------------ detail + scale
  function selectRecipe(name) {
    state.selected = name;
    hideMessage();
    renderList();
    renderDetail();
    if (window.innerWidth <= 800) $("detail-card").scrollIntoView({ behavior: "smooth" });
  }

  function renderDetail() {
    const r = state.selected ? findRecipe(state.selected) : null;
    $("detail").hidden = !r;
    $("detail-empty").hidden = !!r;
    if (!r) return;
    $("detail-title").textContent = r.name;
    $("detail-sub").textContent = plural(r.servings, "serving") + " · " + plural(r.ingredients.length, "ingredient");
    $("detail-sub").classList.remove("scaled-note");
    $("scale-people").value = String(r.servings);
    fillList($("detail-ingredients"), r.lines, false);
    $("detail-notes").textContent = r.notes;
    $("detail-notes-wrap").hidden = !r.notes;
  }

  let scaleSeq = 0;
  async function doScale() {
    const r = findRecipe(state.selected);
    if (!r) return;
    const people = $("scale-people").value.trim();
    const seq = ++scaleSeq;
    try {
      const data = await api("GET", "/api/scale?" + qs([["name", r.name], ["people", people]]));
      if (seq !== scaleSeq) return; // a newer request is on its way
      hideMessage();
      fillList($("detail-ingredients"), data.recipe.lines, false);
      $("detail-sub").textContent = data.from_servings === data.to_servings
        ? plural(r.servings, "serving") + " · " + plural(r.ingredients.length, "ingredient")
        : "Scaled from " + data.from_servings + " to " + plural(data.to_servings, "serving");
      $("detail-sub").classList.toggle("scaled-note", data.from_servings !== data.to_servings);
    } catch (err) {
      if (seq === scaleSeq) showError(err);
    }
  }

  let scaleTimer = null;
  function scaleSoon() {
    clearTimeout(scaleTimer);
    scaleTimer = setTimeout(doScale, 200);
  }

  async function deleteSelected() {
    const r = findRecipe(state.selected);
    if (!r) return;
    if (!window.confirm('Delete the recipe "' + r.name + '"? This cannot be undone.')) return;
    try {
      const data = await api("POST", "/api/delete", { name: r.name });
      state.selected = null;
      state.picks = state.picks.filter((p) => p.name.toLowerCase() !== data.deleted.toLowerCase());
      await loadRecipes();
      renderPicks();
      await buildShop();
      showMessage('Deleted recipe "' + data.deleted + '".', true);
    } catch (err) {
      showError(err);
    }
  }

  // ------------------------------------------------------------ add form
  function openForm() {
    $("add-card").hidden = false;
    $("add-name").focus();
    $("add-card").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function closeForm() { $("add-card").hidden = true; }

  async function submitForm(ev) {
    ev.preventDefault();
    const body = {
      name: $("add-name").value,
      servings: $("add-servings").value.trim(),
      ingredients: $("add-ingredients").value.split("\n").map((s) => s.trim()).filter(Boolean),
      notes: $("add-notes").value.trim(),
    };
    try {
      const data = await api("POST", "/api/add", body);
      $("add-form").reset();
      $("add-servings").value = "2";
      closeForm();
      state.selected = data.recipe.name;
      await loadRecipes();
      const r = data.recipe;
      showMessage('Added recipe "' + r.name + '" (' + plural(r.servings, "serving") + ", " +
        plural(r.ingredients.length, "ingredient") + ").", true);
    } catch (err) {
      showError(err);
    }
  }

  // ------------------------------------------------------------ shopping list
  function renderShopSelect() {
    const sel = $("shop-select");
    const current = sel.value;
    sel.replaceChildren();
    if (!state.recipes.length) {
      const opt = el("option", "", "No recipes yet");
      opt.value = "";
      sel.append(opt);
    }
    for (const r of state.recipes) {
      const opt = el("option", "", r.name);
      opt.value = r.name;
      sel.append(opt);
    }
    if (findRecipe(current)) sel.value = findRecipe(current).name;
    sel.disabled = $("shop-add").disabled = !state.recipes.length;
  }

  function addPick(name, people) {
    const r = findRecipe(name);
    if (!r) return;
    state.picks.push({ name: r.name, people: String(people || r.servings) });
    renderPicks();
    buildShop();
  }

  function renderPicks() {
    const ul = $("shop-picks");
    ul.replaceChildren();
    $("shop-empty").hidden = state.picks.length > 0;
    state.picks.forEach((p, i) => {
      const li = el("li");
      const input = el("input");
      input.type = "number";
      input.min = "1";
      input.step = "1";
      input.value = p.people;
      input.setAttribute("aria-label", "People for " + p.name);
      input.addEventListener("input", () => { p.people = input.value.trim(); shopSoon(); });
      const remove = el("button", "icon-btn", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", "Remove " + p.name);
      remove.addEventListener("click", () => {
        state.picks.splice(i, 1);
        renderPicks();
        buildShop();
      });
      li.append(el("span", "p-name", p.name), input, el("span", "p-label", "people"), remove);
      ul.append(li);
    });
  }

  let shopSeq = 0;
  async function buildShop() {
    const seq = ++shopSeq;
    if (!state.picks.length) {
      $("shop-result").hidden = true;
      return;
    }
    // Always send NAME:PEOPLE so names containing ":" still work.
    const params = state.picks.map((p) => {
      const r = findRecipe(p.name);
      const people = p.people || (r ? String(r.servings) : "");
      return ["spec", p.name + ":" + people];
    });
    try {
      const data = await api("GET", "/api/shop?" + qs(params));
      if (seq !== shopSeq) return;
      hideMessage();
      $("shop-result-title").textContent = "To buy (" + plural(data.recipe_count, "recipe") + ")";
      fillList($("shop-lines"), data.lines, true);
      $("shop-result").hidden = false;
    } catch (err) {
      if (seq === shopSeq) showError(err);
    }
  }

  let shopTimer = null;
  function shopSoon() {
    clearTimeout(shopTimer);
    shopTimer = setTimeout(buildShop, 250);
  }

  async function copyShop() {
    const lines = Array.from($("shop-lines").querySelectorAll("span")).map((s) => "- " + s.textContent);
    const text = $("shop-result-title").textContent + "\n" + lines.join("\n");
    try {
      await navigator.clipboard.writeText(text);
      showMessage("Shopping list copied.", true);
    } catch (e) {
      showMessage("Could not copy automatically. Select the list and copy it by hand.", false);
    }
  }

  // ------------------------------------------------------------ wiring
  function init() {
    $("message-close").addEventListener("click", hideMessage);
    $("new-btn").addEventListener("click", openForm);
    $("add-cancel").addEventListener("click", closeForm);
    $("add-form").addEventListener("submit", submitForm);
    $("delete-btn").addEventListener("click", deleteSelected);

    $("scale-form").addEventListener("submit", (ev) => { ev.preventDefault(); doScale(); });
    $("scale-people").addEventListener("input", scaleSoon);
    for (const b of document.querySelectorAll(".step")) {
      b.addEventListener("click", () => {
        const input = $("scale-people");
        const n = parseInt(input.value, 10) || 1;
        input.value = String(Math.max(1, n + parseInt(b.dataset.step, 10)));
        scaleSoon();
      });
    }
    $("scale-reset").addEventListener("click", () => { hideMessage(); renderDetail(); });
    $("add-to-shop").addEventListener("click", () => {
      addPick(state.selected, $("scale-people").value.trim());
      showMessage("Added to the shopping list.", true);
    });

    $("shop-add").addEventListener("click", () => addPick($("shop-select").value));
    $("shop-clear").addEventListener("click", () => { state.picks = []; renderPicks(); buildShop(); });
    $("shop-copy").addEventListener("click", copyShop);

    renderPicks();
    loadRecipes().catch(showError);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
