(function () {
  "use strict";

  function setupIndexFilters() {
    const grid = document.getElementById("paperGrid");
    const searchInput = document.getElementById("searchInput");
    const filterButtons = Array.from(document.querySelectorAll(".filter-btn"));
    const emptyTemplate = document.getElementById("emptyStateTemplate");

    if (!grid || !searchInput || filterButtons.length === 0) {
      return;
    }

    let activeLang = "all";
    const cards = Array.from(grid.querySelectorAll(".paper-card"));

    function update() {
      const keyword = (searchInput.value || "").trim().toLowerCase();
      let visibleCount = 0;

      cards.forEach((card) => {
        const lang = card.getAttribute("data-lang") || "";
        const searchText = (card.getAttribute("data-search") || "").toLowerCase();
        const langOk = activeLang === "all" || lang === activeLang;
        const keywordOk = !keyword || searchText.includes(keyword);
        const visible = langOk && keywordOk;
        card.style.display = visible ? "" : "none";
        if (visible) {
          visibleCount += 1;
        }
      });

      const oldEmpty = grid.querySelector(".empty-state");
      if (oldEmpty) {
        oldEmpty.remove();
      }
      if (visibleCount === 0 && emptyTemplate && "content" in emptyTemplate) {
        grid.appendChild(emptyTemplate.content.cloneNode(true));
      }
    }

    filterButtons.forEach((button) => {
      button.addEventListener("click", () => {
        filterButtons.forEach((btn) => btn.classList.remove("active"));
        button.classList.add("active");
        activeLang = button.getAttribute("data-filter") || "all";
        update();
      });
    });

    searchInput.addEventListener("input", update);
    update();
  }

  function setupArticleToc() {
    const links = Array.from(document.querySelectorAll(".toc-link"));
    if (links.length === 0) {
      return;
    }
    const sections = links
      .map((link) => {
        const id = (link.getAttribute("href") || "").replace("#", "");
        const section = id ? document.getElementById(id) : null;
        return section ? { link, section } : null;
      })
      .filter(Boolean);

    if (sections.length === 0) {
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const found = sections.find((item) => item.section === entry.target);
          if (!found) {
            return;
          }
          if (entry.isIntersecting) {
            links.forEach((link) => link.classList.remove("is-active"));
            found.link.classList.add("is-active");
          }
        });
      },
      {
        rootMargin: "-35% 0px -55% 0px",
        threshold: 0.01,
      }
    );

    sections.forEach((item) => observer.observe(item.section));
  }

  setupIndexFilters();
  setupArticleToc();
})();
