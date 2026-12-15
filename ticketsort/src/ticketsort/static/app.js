/* ticketsort web page. Plain JavaScript, no libraries.
 * All user data is put on the page with textContent, never innerHTML.
 */
(function () {
  "use strict";

  var NETWORK_ERROR =
    "Cannot reach the ticketsort server. Check that 'ticketsort web' is still running, then try again.";
  var MAX_IMPORT_BYTES = 20 * 1024;

  var meta = document.querySelector('meta[name="ticketsort-token"]');
  var token = meta ? meta.getAttribute("content") : "";

  function $(id) {
    return document.getElementById(id);
  }

  function plural(count, word) {
    return count + " " + word + (count === 1 ? "" : "s");
  }

  function ticketCount(count) {
    return "(" + plural(count, "ticket") + ")";
  }

  function showMessage(el, text, kind) {
    el.textContent = text || "";
    el.className = "message" + (kind ? " " + kind : "");
    el.hidden = !text;
  }

  function showBanner(text) {
    var banner = $("global-error");
    banner.textContent = text || "";
    banner.hidden = !text;
  }

  // Calls the JSON API. Resolves with the parsed body, or rejects with an Error
  // whose message is a plain sentence for the user.
  function api(method, path, body) {
    var options = { method: method, headers: {}, cache: "no-store" };
    if (method === "POST") {
      options.headers["Content-Type"] = "application/json";
      options.headers["X-Token"] = token;
      options.body = JSON.stringify(body || {});
    }
    return fetch(path, options).then(
      function (response) {
        return response.text().then(function (text) {
          var data = null;
          try {
            data = text ? JSON.parse(text) : null;
          } catch (parseError) {
            data = null;
          }
          if (!response.ok) {
            var message = data && data.error
              ? data.error
              : "The server answered with an unexpected status (" + response.status + ").";
            throw new Error(message);
          }
          return data;
        });
      },
      function () {
        throw new Error(NETWORK_ERROR);
      }
    );
  }

  // Runs a form action: disables the button, shows success or the error, then refreshes.
  function bindForm(form, messageEl, action) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var button = form.querySelector("button[type=submit]");
      button.disabled = true;
      showMessage(messageEl, "", "");
      action()
        .then(function (successText) {
          showMessage(messageEl, successText, "ok");
          return refresh();
        })
        .catch(function (error) {
          showMessage(messageEl, error.message, "error");
        })
        .then(function () {
          button.disabled = false;
        });
    });
  }

  // ---------------------------------------------------------------- rendering

  function renderMovies(movies) {
    var list = $("movie-list");
    list.textContent = "";
    if (!movies.length) {
      var empty = document.createElement("li");
      empty.className = "empty";
      empty.textContent = "No movies yet.";
      list.appendChild(empty);
      return;
    }
    movies.forEach(function (movie) {
      var item = document.createElement("li");
      item.className = "movie-item";

      var code = document.createElement("span");
      code.className = "code";
      code.textContent = movie.code;

      var title = document.createElement("span");
      title.className = "movie-title";
      title.textContent = movie.title;

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn danger small";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", "Remove movie " + movie.code);
      remove.addEventListener("click", function () {
        removeMovie(movie.code, remove);
      });

      item.appendChild(code);
      item.appendChild(title);
      item.appendChild(remove);
      list.appendChild(item);
    });
  }

  function ticketChips(codes) {
    var chips = document.createElement("ul");
    chips.className = "chips";
    codes.forEach(function (code) {
      var chip = document.createElement("li");
      chip.className = "chip";
      chip.textContent = code;
      chips.appendChild(chip);
    });
    return chips;
  }

  function renderSort(result) {
    var container = $("groups");
    container.textContent = "";
    var total = result.unsorted.length;
    result.groups.forEach(function (group) {
      total += group.tickets.length;
    });
    $("ticket-total").textContent = total ? plural(total, "ticket") + " in total" : "";

    if (!result.groups.length && !result.unsorted.length) {
      var none = document.createElement("p");
      none.className = "empty";
      none.textContent = "No tickets yet.";
      container.appendChild(none);
      return;
    }

    result.groups.forEach(function (group) {
      var article = document.createElement("article");
      article.className = "group";

      var head = document.createElement("header");
      head.className = "group-head";
      var code = document.createElement("span");
      code.className = "code";
      code.textContent = group.code;
      var title = document.createElement("span");
      title.className = "group-title";
      title.textContent = group.title + " " + ticketCount(group.tickets.length);
      head.appendChild(code);
      head.appendChild(title);
      article.appendChild(head);

      if (group.tickets.length) {
        article.appendChild(ticketChips(group.tickets));
      } else {
        var none = document.createElement("p");
        none.className = "empty";
        none.textContent = "No tickets for this movie yet.";
        article.appendChild(none);
      }
      container.appendChild(article);
    });

    var unsorted = document.createElement("article");
    unsorted.className = "group unsorted";
    var uhead = document.createElement("header");
    uhead.className = "group-head";
    var ulabel = document.createElement("span");
    ulabel.className = "group-title";
    ulabel.textContent = "UNSORTED " + ticketCount(result.unsorted.length);
    uhead.appendChild(ulabel);
    unsorted.appendChild(uhead);
    var ucaption = document.createElement("p");
    ucaption.className = "hint";
    ucaption.textContent = "Tickets that match no movie code.";
    unsorted.appendChild(ucaption);
    if (result.unsorted.length) {
      unsorted.appendChild(ticketChips(result.unsorted));
    }
    container.appendChild(unsorted);
  }

  // ---------------------------------------------------------------- actions

  function refresh() {
    return Promise.all([api("GET", "/api/movies"), api("GET", "/api/sort")]).then(
      function (results) {
        renderMovies(results[0].movies);
        renderSort(results[1]);
        showBanner("");
      },
      function (error) {
        showBanner(error.message);
      }
    );
  }

  function removeMovie(code, button) {
    var ok = window.confirm(
      "Remove movie " + code + "? Its tickets will become UNSORTED. The tickets are kept."
    );
    if (!ok) {
      return;
    }
    button.disabled = true;
    api("POST", "/api/movie/remove", { code: code })
      .then(function (movie) {
        showMessage($("movies-message"), "Removed movie " + movie.code + ".", "ok");
        return refresh();
      })
      .catch(function (error) {
        showMessage($("movies-message"), error.message, "error");
      })
      .then(function () {
        button.disabled = false;
      });
  }

  bindForm($("movie-form"), $("movie-message"), function () {
    var form = $("movie-form");
    return api("POST", "/api/movie/add", {
      code: $("movie-code").value,
      title: $("movie-title").value,
    }).then(function (movie) {
      form.reset();
      return "Added movie " + movie.code + ": " + movie.title;
    });
  });

  bindForm($("ticket-form"), $("ticket-message"), function () {
    var form = $("ticket-form");
    return api("POST", "/api/ticket/add", { code: $("ticket-code").value }).then(function (ticket) {
      form.reset();
      return "Added ticket " + ticket.code;
    });
  });

  // Reads the chosen file into the textarea so the same import path is used.
  $("import-file").addEventListener("change", function (event) {
    var file = event.target.files && event.target.files[0];
    if (!file) {
      return;
    }
    if (file.size > MAX_IMPORT_BYTES) {
      showMessage(
        $("import-message"),
        "That file is too big for the page (limit 20 KB). Use the command line: ticketsort ticket import FILE",
        "error"
      );
      event.target.value = "";
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      $("import-text").value = String(reader.result || "");
      showMessage($("import-message"), "", "");
    };
    reader.onerror = function () {
      showMessage($("import-message"), "Could not read that file.", "error");
    };
    reader.readAsText(file, "utf-8");
  });

  bindForm($("import-form"), $("import-message"), function () {
    var text = $("import-text").value;
    if (!text.trim()) {
      return Promise.reject(new Error("Paste some ticket codes or choose a text file first."));
    }
    // The server limit applies to the whole JSON body, so measure that (escaping adds bytes).
    var bodySize = new Blob([JSON.stringify({ text: text })]).size;
    if (bodySize > MAX_IMPORT_BYTES) {
      return Promise.reject(new Error(
        "That text is too big for the page (limit 20 KB). Save it to a text file and use the command line: ticketsort ticket import FILE"
      ));
    }
    return api("POST", "/api/ticket/import", { text: text }).then(function (result) {
      var lines = [
        "Imported " + plural(result.imported, "ticket") + ", " +
          "skipped " + plural(result.skipped_duplicates, "duplicate") + ", " +
          plural(result.invalid_lines.length, "invalid line") + ".",
      ];
      if (result.invalid_lines.length) {
        lines.push("Invalid line numbers: " + result.invalid_lines.join(", ") + ".");
      }
      $("import-text").value = "";
      $("import-file").value = "";
      return lines.join(" ");
    });
  });

  refresh();
})();
