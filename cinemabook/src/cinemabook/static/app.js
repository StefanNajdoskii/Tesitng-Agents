"use strict";

(function () {
  const TOKEN = document.querySelector('meta[name="api-token"]').content;
  const TYPES = ["adult", "child", "student"];

  const state = {
    movies: [],
    screenings: [],
    filter: "",
    currentId: null,
    seatData: null,
    selection: new Map(), // seat name -> ticket type, in click order
  };

  const $ = (id) => document.getElementById(id);

  // ---------------------------------------------------------------- helpers

  function el(tag, opts, children) {
    const node = document.createElement(tag);
    if (opts) {
      if (opts.cls) node.className = opts.cls;
      if (opts.text !== undefined) node.textContent = String(opts.text);
      if (opts.attrs) {
        for (const [k, v] of Object.entries(opts.attrs)) node.setAttribute(k, v);
      }
    }
    (children || []).forEach((c) => node.appendChild(c));
    return node;
  }

  function money(cents) {
    const n = Math.abs(Number(cents) || 0);
    const sign = Number(cents) < 0 ? "-" : "";
    return sign + Math.floor(n / 100) + "." + String(n % 100).padStart(2, "0");
  }

  let messageTimer = null;
  function showMessage(text, kind) {
    const box = $("message");
    box.textContent = text;
    box.className = "message " + (kind || "ok");
    box.hidden = false;
    clearTimeout(messageTimer);
    messageTimer = setTimeout(() => { box.hidden = true; }, kind === "error" ? 8000 : 4000);
  }
  const showError = (text) => showMessage(text, "error");

  async function api(method, path, body) {
    const opts = { method: method, headers: {} };
    if (method === "POST") {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-Token"] = TOKEN;
      opts.body = JSON.stringify(body || {});
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (e) {
      throw new Error("Cannot reach the cinemabook server. Is it still running?");
    }
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      throw new Error((data && data.error) || ("Request failed (" + res.status + ")"));
    }
    return data;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function currentScreening() {
    return state.seatData ? state.seatData.screening : null;
  }

  // ---------------------------------------------------------------- movies

  async function loadMovies() {
    const data = await api("GET", "/api/movies");
    state.movies = data.movies;
    renderMovies();
  }

  function renderMovies() {
    const list = $("movie-list");
    clear(list);
    state.movies.forEach((m) => {
      list.appendChild(el("li", null, [
        el("span", { cls: "id-tag", text: m.id }),
        el("span", { text: m.title }),
      ]));
    });
    $("movie-empty").hidden = state.movies.length > 0;

    const select = $("screening-movie");
    const keep = select.value;
    clear(select);
    if (!state.movies.length) {
      select.appendChild(el("option", { text: "Add a movie first", attrs: { value: "" } }));
    }
    state.movies.forEach((m) => {
      select.appendChild(el("option", { text: m.title, attrs: { value: String(m.id) } }));
    });
    if (keep && state.movies.some((m) => String(m.id) === keep)) select.value = keep;

    const filter = $("screening-filter");
    clear(filter);
    filter.appendChild(el("option", { text: "All movies", attrs: { value: "" } }));
    state.movies.forEach((m) => {
      filter.appendChild(el("option", { text: m.title, attrs: { value: String(m.id) } }));
    });
    filter.value = state.filter;
  }

  $("movie-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = $("movie-title");
    try {
      const movie = await api("POST", "/api/movie/add", { title: input.value });
      input.value = "";
      await loadMovies();
      $("screening-movie").value = String(movie.id);
      showMessage("Added movie " + movie.id + ": " + movie.title);
    } catch (e) {
      showError(e.message);
    }
  });

  // ---------------------------------------------------------------- screenings

  async function loadScreenings() {
    const q = state.filter ? "?movie=" + encodeURIComponent(state.filter) : "";
    const data = await api("GET", "/api/screenings" + q);
    state.screenings = data.screenings;
    renderScreenings();
  }

  function renderScreenings() {
    const list = $("screening-list");
    clear(list);
    state.screenings.forEach((s) => {
      const btn = el("button", {
        cls: "screening-item" + (s.id === state.currentId ? " active" : ""),
        attrs: { type: "button" },
      }, [
        el("span", { cls: "s-title", text: s.title }),
        el("span", {
          cls: "s-meta",
          text: "#" + s.id + " · " + s.date + " " + s.time + " · " +
            s.rows + "x" + s.seats_per_row + " · free " + s.free + "/" + s.capacity,
        }),
      ]);
      btn.addEventListener("click", () => selectScreening(s.id));
      list.appendChild(el("li", null, [btn]));
    });
    $("screening-empty").hidden = state.screenings.length > 0;
  }

  $("screening-filter").addEventListener("change", async (ev) => {
    state.filter = ev.target.value;
    try { await loadScreenings(); } catch (e) { showError(e.message); }
  });

  function intOrNull(value) {
    const n = Number(value);
    return value !== "" && Number.isInteger(n) ? n : null;
  }

  $("screening-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const movieId = intOrNull($("screening-movie").value);
    if (movieId === null) {
      showError("Add a movie first, then pick it for the screening.");
      return;
    }
    const body = {
      movie_id: movieId,
      date: $("screening-date").value,
      time: $("screening-time").value,
      rows: intOrNull($("screening-rows").value),
      seats_per_row: intOrNull($("screening-seats").value),
      adult: $("price-adult").value,
      child: $("price-child").value,
      student: $("price-student").value,
    };
    if (body.rows === null) { showError("Rows must be a whole number from 1 to 26."); return; }
    if (body.seats_per_row === null) { showError("Seats per row must be a whole number from 1 to 50."); return; }
    try {
      const s = await api("POST", "/api/screening/add", body);
      showMessage("Added screening " + s.id + ": " + s.title + " on " + s.date + " at " + s.time);
      await loadScreenings();
      await selectScreening(s.id);
    } catch (e) {
      showError(e.message);
    }
  });

  // ---------------------------------------------------------------- screening view

  async function selectScreening(id) {
    if (id !== state.currentId) state.selection.clear();
    state.currentId = id;
    try {
      await refreshScreening();
    } catch (e) {
      showError(e.message);
    }
    renderScreenings();
  }

  async function refreshScreening() {
    if (state.currentId === null) return;
    const id = encodeURIComponent(state.currentId);
    const [seats, bookings, report] = await Promise.all([
      api("GET", "/api/seats?screening=" + id),
      api("GET", "/api/bookings?screening=" + id),
      api("GET", "/api/report?screening=" + id),
    ]);
    state.seatData = seats;
    // drop selected seats that someone else booked meanwhile
    const booked = new Set();
    seats.rows.forEach((r) => r.seats.forEach((s) => { if (s.booked) booked.add(s.seat); }));
    for (const name of Array.from(state.selection.keys())) {
      if (booked.has(name)) state.selection.delete(name);
    }
    $("no-screening").hidden = true;
    $("screening-view").hidden = false;
    renderHeader();
    renderSeatMap();
    renderSelection();
    renderBookings(bookings.bookings);
    renderReport(report);
  }

  function renderHeader() {
    const s = currentScreening();
    const d = state.seatData;
    $("view-title").textContent = s.title;
    $("view-sub").textContent = "Screening " + s.id + " · " + s.date + " at " + s.time +
      " · adult " + money(s.price_adult) + ", child " + money(s.price_child) +
      ", student " + money(s.price_student);
    $("view-free").textContent = d.free + " of " + d.capacity + " seats free";
  }

  function renderSeatMap() {
    const map = $("seat-map");
    clear(map);
    state.seatData.rows.forEach((row) => {
      const rowNode = el("div", { cls: "seat-row", attrs: { role: "row" } }, [
        el("span", { cls: "row-label", text: row.label }),
      ]);
      row.seats.forEach((seat) => {
        const selected = state.selection.has(seat.seat);
        const cls = "seat" + (seat.booked ? " booked" : selected ? " selected" : "");
        const status = seat.booked ? "booked" : selected ? "selected" : "free";
        const btn = el("button", {
          cls: cls,
          text: seat.number,
          attrs: {
            type: "button",
            role: "gridcell",
            title: seat.seat + " (" + status + ")",
            "aria-label": "Seat " + seat.seat + ", " + status,
            "aria-pressed": selected ? "true" : "false",
          },
        });
        if (seat.booked) {
          btn.disabled = true;
        } else {
          btn.addEventListener("click", () => toggleSeat(seat.seat));
        }
        rowNode.appendChild(btn);
      });
      map.appendChild(rowNode);
    });
  }

  function toggleSeat(name) {
    if (state.selection.has(name)) state.selection.delete(name);
    else state.selection.set(name, "adult");
    renderSeatMap();
    renderSelection();
  }

  function priceFor(type) {
    const s = currentScreening();
    return s ? s["price_" + type] : 0;
  }

  function renderSelection() {
    const list = $("selection-list");
    clear(list);
    let total = 0;
    state.selection.forEach((type, name) => {
      total += priceFor(type);
      const select = el("select", { attrs: { "aria-label": "Ticket type for " + name } });
      TYPES.forEach((t) => {
        select.appendChild(el("option", { text: t + " (" + money(priceFor(t)) + ")", attrs: { value: t } }));
      });
      select.value = type;
      select.addEventListener("change", () => {
        state.selection.set(name, select.value);
        renderSelection();
      });
      const remove = el("button", {
        cls: "remove-seat", text: "×",
        attrs: { type: "button", "aria-label": "Remove seat " + name, title: "Remove" },
      });
      remove.addEventListener("click", () => toggleSeat(name));
      list.appendChild(el("li", null, [
        el("span", { cls: "seat-name", text: name }),
        select,
        el("span", { cls: "price", text: money(priceFor(type)) }),
        remove,
      ]));
    });
    $("selection-empty").hidden = state.selection.size > 0;
    $("selection-total").textContent = money(total);
    $("book-btn").disabled = state.selection.size === 0;
    $("clear-btn").disabled = state.selection.size === 0;
  }

  $("clear-btn").addEventListener("click", () => {
    state.selection.clear();
    renderSeatMap();
    renderSelection();
  });

  $("book-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (state.currentId === null || state.selection.size === 0) {
      showError("Select at least one free seat first.");
      return;
    }
    const seats = Array.from(state.selection, ([seat, type]) => ({ seat: seat, type: type }));
    try {
      const b = await api("POST", "/api/book", {
        screening_id: state.currentId,
        customer_name: $("customer-name").value,
        seats: seats,
      });
      state.selection.clear();
      $("customer-name").value = "";
      showMessage("Booking " + b.id + " for " + b.customer_name + ": " +
        b.seats.map((s) => s.seat).join(" ") + " · total " + money(b.total_cents));
    } catch (e) {
      showError(e.message);
    }
    await refreshAll();
  });

  function renderBookings(bookings) {
    const list = $("booking-list");
    clear(list);
    bookings.forEach((b) => {
      const seatsText = b.seats.map((s) => s.seat + " " + s.type).join(", ");
      const cancel = el("button", { cls: "btn danger", text: "Cancel", attrs: { type: "button" } });
      cancel.addEventListener("click", () => cancelBooking(b));
      list.appendChild(el("li", null, [
        el("div", { cls: "b-main" }, [
          el("span", { cls: "b-name", text: "#" + b.id + "  " + b.customer_name }),
          el("span", { cls: "b-seats", text: seatsText }),
        ]),
        el("div", { cls: "b-side" }, [
          el("span", { cls: "b-total", text: money(b.total_cents) }),
          cancel,
        ]),
      ]));
    });
    $("booking-empty").hidden = bookings.length > 0;
  }

  async function cancelBooking(b) {
    const ok = window.confirm("Cancel booking " + b.id + " for " + b.customer_name + "?");
    if (!ok) return;
    try {
      const r = await api("POST", "/api/cancel", { booking_id: b.id });
      const word = r.seats_freed === 1 ? "seat" : "seats";
      showMessage("Cancelled booking " + r.id + " (" + r.seats_freed + " " + word +
        " freed, refund " + money(r.refund_cents) + ")");
    } catch (e) {
      showError(e.message);
    }
    await refreshAll();
  }

  function renderReport(r) {
    $("r-capacity").textContent = r.capacity;
    $("r-sold").textContent = r.sold;
    $("r-free").textContent = r.free;
    $("r-revenue").textContent = money(r.revenue_cents);
    const t = r.sold_by_type;
    $("r-types").textContent = "Sold by type: adult " + t.adult + ", child " + t.child +
      ", student " + t.student + " · " + r.bookings + (r.bookings === 1 ? " booking" : " bookings");
  }

  async function refreshAll() {
    try {
      await refreshScreening();
      await loadScreenings();
    } catch (e) {
      showError(e.message);
    }
  }

  // ---------------------------------------------------------------- start

  (async function init() {
    const today = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    $("screening-date").value = today.getFullYear() + "-" + pad(today.getMonth() + 1) + "-" + pad(today.getDate());
    $("screening-time").value = "19:30";
    renderSelection();
    try {
      await loadMovies();
      await loadScreenings();
    } catch (e) {
      showError(e.message);
    }
  })();
})();
