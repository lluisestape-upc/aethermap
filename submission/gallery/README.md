# Gallery — AetherMap impact maps

Two baked demo maps (open in a browser; click **⬇ PNG** or press `P` for a
full-resolution export; press `R` to recenter, `M`/♪ to *hear* the radius):

1. **GitLab hero** — [`examples/gitlab_can_impact.html`](../../examples/gitlab_can_impact.html)
   The blast radius of `can?` (`lib/gitlab/allowable.rb`), GitLab's central
   permission check: **2,250 downstream defs · 1,236 source files · CRITICAL**,
   rendered as 320 nodes across 14+ module clusters. Almost every node carries
   the amber **no-test-in-radius** ring — the untested-blast-zone story in one
   image.
2. **Django** — [`examples/django_validationerror_impact.html`](../../examples/django_validationerror_impact.html)
   `ValidationError` rippling through forms/db/contrib/core: 241 nodes,
   18 modules, CRITICAL.

A static PNG snapshot of the GitLab map (the kind CI embeds in MR comments,
rendered without a browser) is at
[`examples/gitlab_can_impact.png`](../../examples/gitlab_can_impact.png).

## Reproducible shots

### 1. Overview — the module galaxy
```js
window.aether.clearHover(); window.aether.recenter();
```

### 2. Hover isolation — one hub and exactly what it touches
```js
window.aether.hover('UniqueConstraint.validate');   // any name or fqn fragment
```

### 3. Zoomed detail — caller→callee arrows + test rings
```js
window.aether.zoomTo('UniqueConstraint.validate', 1.9);
```

### 4. The ripple (for video) — play sound + synced pulse
```js
window.aether.play();
```

Scripting API on `window.aether`: `recenter() · freeze() · find(q) · hover(q)
· clearHover() · zoomTo(q, scale) · exportPNG() · play() · nodes · edges · cam`.
