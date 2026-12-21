(function () {
  var list = document.getElementById("release-list");
  var status = document.getElementById("release-status");
  if (!list) {
    return;
  }

  function text(value) {
    return typeof value === "string" ? value : "";
  }

  function isOwnerHost(hostname) {
    var host = hostname.toLowerCase();
    var roots = ["oceandata.org", "researchvessels.org", "oceanbytes.org", "macrofirm.org"];
    var i;
    for (i = 0; i < roots.length; i += 1) {
      if (host === roots[i] || host.endsWith("." + roots[i])) {
        return true;
      }
    }
    return false;
  }

  function safeUrl(href) {
    if (typeof href !== "string") {
      return null;
    }
    var trimmed = href.trim();
    if (!trimmed) {
      return null;
    }
    try {
      var url = new URL(trimmed, window.location.origin);
      if (url.protocol !== "https:" && url.protocol !== "http:") {
        return null;
      }
      return url;
    } catch (error) {
      return null;
    }
  }

  function makeLink(href, label) {
    var url = safeUrl(href);
    var name = text(label);
    if (!url || !name) {
      return null;
    }
    var anchor = document.createElement("a");
    anchor.href = url.href;
    anchor.textContent = name;
    if (!isOwnerHost(url.hostname)) {
      anchor.target = "_blank";
      anchor.rel = "noopener";
      var hint = document.createElement("span");
      hint.className = "visually-hidden";
      hint.textContent = " (opens in a new tab)";
      anchor.appendChild(hint);
    }
    return anchor;
  }

  var emptyMessage = "Coming soon. Datasets will be published here as they are cleared for public release.";

  function addFact(dl, term, value) {
    if (!value) {
      return;
    }
    var row = document.createElement("div");
    var dt = document.createElement("dt");
    var dd = document.createElement("dd");
    dt.textContent = term;
    dd.textContent = value;
    row.appendChild(dt);
    row.appendChild(dd);
    dl.appendChild(row);
  }

  function showEmpty() {
    var panel = document.createElement("div");
    var copy = document.createElement("p");
    panel.className = "empty-state";
    copy.textContent = emptyMessage;
    panel.appendChild(copy);
    list.replaceChildren(panel);
  }

  function renderRelease(item) {
    var title = text(item.title);
    if (!title) {
      return null;
    }

    var article = document.createElement("article");
    article.className = "release";

    var label = text(item.label);
    if (label) {
      var kicker = document.createElement("p");
      kicker.className = "kicker";
      kicker.textContent = label;
      article.appendChild(kicker);
    }

    var heading = document.createElement("h2");
    heading.textContent = title;
    article.appendChild(heading);

    var description = text(item.description);
    if (description) {
      var copy = document.createElement("p");
      copy.textContent = description;
      article.appendChild(copy);
    }

    var facts = document.createElement("dl");
    facts.className = "release-facts";
    addFact(facts, "Format", text(item.format));
    addFact(facts, "License", text(item.license));
    addFact(facts, "How to cite", text(item.citation));
    if (facts.childNodes.length) {
      article.appendChild(facts);
    }

    var download = makeLink(item.download, text(item.downloadLabel) || "Download");
    if (download) {
      download.className = "btn-foam";
      article.appendChild(download);
      var urlLine = document.createElement("p");
      urlLine.className = "file-url";
      var urlLink = makeLink(item.download, text(item.download));
      if (urlLink) {
        urlLine.appendChild(urlLink);
      }
      article.appendChild(urlLine);
    }

    if (Array.isArray(item.related) && item.related.length) {
      var related = document.createElement("ul");
      related.className = "related-links";
      item.related.forEach(function (entry) {
        if (!entry || typeof entry !== "object") {
          return;
        }
        var link = makeLink(entry.href, text(entry.label));
        if (!link) {
          return;
        }
        var li = document.createElement("li");
        li.appendChild(link);
        related.appendChild(li);
      });
      if (related.childNodes.length) {
        article.appendChild(related);
      }
    }

    return article;
  }

  function setStatus(message) {
    if (status) {
      status.textContent = message;
    }
  }

  function showError() {
    var panel = document.createElement("div");
    var copy = document.createElement("p");
    var retry = document.createElement("button");
    panel.className = "empty-state";
    copy.textContent = "The data release list could not be loaded.";
    retry.type = "button";
    retry.className = "btn-foam";
    retry.textContent = "Retry";
    retry.addEventListener("click", function () {
      loadReleases();
    });
    panel.appendChild(copy);
    panel.appendChild(retry);
    list.replaceChildren(panel);
  }

  function loadReleases() {
    setStatus("Loading data releases.");

    fetch("data/releases.json", { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Could not load data releases.");
        }
        return response.json();
      })
      .then(function (data) {
        var releases = data && Array.isArray(data.releases) ? data.releases : null;
        if (!releases) {
          throw new Error("Data releases file is not in the expected shape.");
        }

        var fragment = document.createDocumentFragment();
        var count = 0;
        releases.forEach(function (item) {
          if (!item || typeof item !== "object") {
            return;
          }
          var card = renderRelease(item);
          if (card) {
            fragment.appendChild(card);
            count += 1;
          }
        });

        if (count === 0) {
          showEmpty();
          setStatus("No datasets published yet.");
          return;
        }
        list.replaceChildren(fragment);
        setStatus(count === 1 ? "Showing 1 data release." : "Showing " + count + " data releases.");
      })
      .catch(function () {
        showError();
        setStatus("The data release list could not be loaded.");
      });
  }

  loadReleases();
})();
