# Frontend redesign: design (approved 2026-12-24)

**Intent.** Make the public site and dashboard look like a professional product, so people trust Kai with
their email and calendar. Primary audience of the public site: people who would sign up and use Kai.

**Goals**
- One visual system: white and cool-grey surfaces, ink text, one deep green for actions, amber only when
  something needs attention. One typeface. Matching light and dark modes.
- Home page: a real approval exchange first, then what Kai handles, apps, approval and privacy, how to start.
- Dashboard menu grouped: daily use (Overview, Tasks, Chat history), what Kai knows (Memory, Knowledge),
  setup (WhatsApp, Apps, Alerts), then Activity. Overview shows unfinished setup, tasks due, recent activity.
- Shared page header, list, form, empty and error patterns on every dashboard page.
- One shared layout for the other public pages. Results and team move to About.
- Works on phones and by keyboard; respects reduced motion.

**Constraints.** Every existing dashboard feature, every URL, and the backend stay as they are. Legal wording
is unchanged. Claims the product does not support are removed; paid plans are shown as planned.

**Anti-goals.** Gradients, glows, glass cards, a different accent per card, invented metrics or customers.

**Approaches**
1. *Retheme only* (change colour tokens): quick, but leaves the page structure and hard-coded colours.
2. *New tokens and shared components, then rebuild each page on them* (picked): consistent, keeps the
   existing data logic, more work.
3. *New app from scratch*: cleanest markup, but risks losing working dashboard behaviour.

**Left to the builder.** Exact typeface, shades, spacing, copy within the limits above.
