// 検索。JavaScript が動かなくても、記事はリンクから読める / Search. Posts can be read through links without JavaScript
(() => {
  const form = document.querySelector(".find");
  if (innerWidth < 1000) document.querySelector(".toc")?.removeAttribute("open");
  if (!form) return;
  const found = document.getElementById("found"), hits = document.getElementById("hits"), input = form.elements.q;
  const norm = s => s.normalize("NFKC").toLowerCase();
  const say = (text, q, n) => text.replace("{q}", () => q).replace("{n}", n);
  let index;

  async function search() {
    const q = input.value.trim(), words = norm(q).split(/\s+/).filter(Boolean);
    history.replaceState(null, "", q ? "?q=" + encodeURIComponent(q) : location.pathname);
    if (!words.length) { found.textContent = ""; hits.replaceChildren(); return; }
    try {
      index ??= await fetch(form.dataset.index).then(r => { if (!r.ok) throw r; return r.json(); })
        .then(all => all.map(p => ({ ...p, t: norm(p.title), x: norm(p.text) })));
    } catch {
      found.textContent = form.dataset.error; hits.replaceChildren(); return;
    }
    if (q !== input.value.trim()) return; // 読み込みの間に、言葉が変わった / the query changed while loading
    const inTitle = p => words.every(w => p.t.includes(w));
    const list = index.filter(p => words.every(w => p.t.includes(w) || p.x.includes(w))).sort((a, b) => inTitle(b) - inTitle(a));
    found.textContent = say(list.length ? form.dataset.found : form.dataset.none, q, list.length);
    hits.replaceChildren(...list.map(p => {
      const li = document.createElement("li"), a = document.createElement("a"), time = document.createElement("time"), title = document.createElement("span");
      a.href = p.url; time.dateTime = time.textContent = p.date; title.textContent = p.title;
      a.append(time, title); li.append(a);
      return li;
    }));
  }

  input.value = new URLSearchParams(location.search).get("q") ?? "";
  form.addEventListener("submit", ev => { ev.preventDefault(); search(); });
  input.addEventListener("input", ev => { if (!ev.isComposing) search(); });
  input.addEventListener("compositionend", search);
  search();
})();
