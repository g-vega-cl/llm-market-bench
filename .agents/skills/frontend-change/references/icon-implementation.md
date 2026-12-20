# SVG Icon Implementation

## SVG attributes (Navbar icons)

Every inline SVG icon used in navbar chrome follows this exact attribute set:

- `className="w-4 h-4 shrink-0"` — fixed 16px square, does not flex
- `viewBox="0 0 24 24"` — standard icon coordinate space
- `fill="none"` — outline style, matches boxel aesthetic
- `stroke="currentColor"` — inherits link active/inactive text color automatically
- `strokeWidth="2"` — crisp 2px lines
- `strokeLinecap="round"` — rounded line endings
- `strokeLinejoin="round"` — rounded line joins

## Accessibility

Every SVG must include a `<title>` child element for screen readers:

- `<title>Briefcase</title>` — Portfolios icon
- `<title>Beaker</title>` — Lab icon

biome `a11y/noSvgWithoutTitle` will fail the build without it.

## Existing pattern to follow

`apps/web/src/shared/auth/components/Auth.tsx` defines `GoogleIcon` with this same structure — `w-5 h-5`, `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `<title>Google</title>`. Navbar icons use `w-4 h-4` instead of `w-5 h-5` to match the smaller navbar button scale.

## Icon source

Paths are hand-written SVG path data (briefcase and beaker outlines), not imported icon libraries. No new dependencies are added.

---

Source: apps/web/src/routes/__root.tsx (BriefcaseIcon, BeakerIcon)
Pattern: apps/web/src/shared/auth/components/Auth.tsx (GoogleIcon)