# UI/UX Design Specification
## AI-Powered Git Repository Intelligence

**Version:** 1.0  
**Status:** Proposed design direction  
**Surfaces:** Web dashboard and VS Code extension

## 1. Product experience

The product helps developers move from a GitHub commit to a useful explanation of changed behavior, test outcomes and code quality findings. The dashboard is the primary workspace for historical exploration. The VS Code extension brings relevant findings into the editor.

The visual direction is restrained, precise and developer-focused. Use Vercel's Web Interface Guidelines and Geist Design System as references. Create an independent product identity without copying Vercel branding.

## 2. Experience principles

- Put repository data and actionable findings first.
- Use typography, alignment and spacing to establish hierarchy.
- Keep surfaces quiet. Use borders for structure and color for meaningful states.
- Show evidence beside conclusions. Label AI hypotheses and confidence clearly.
- Prefer tables and timelines for dense information. Use charts only when they answer a specific question.
- Make every control work and provide a next step for empty and error states.
- Keep motion brief and respect reduced-motion preferences.

### Avoid

- Decorative gradients, glowing backgrounds and floating illustration blobs.
- Oversized hero headlines in the authenticated workspace.
- A grid of identical cards for every piece of information.
- Decorative AI sparkle icons on routine actions.
- Arbitrary charts, invented scores and unsupported claims.
- Excessive pill badges, shadows, rounded containers and nested cards.
- Generic filler such as "Unlock powerful insights."

## 3. Application structure

### Web dashboard

Proposed desktop shell

~~~text
+------------------+--------------------------------------------+
| Product          | Repository / Branch / Current page         |
| Repository       +--------------------------------------------+
| selector         | Page title                   Main action   |
|                  | Context, filters and date range           |
| Overview         +--------------------------------------------+
| Commits          | Main content                               |
| Findings         | Tables, timelines, diffs or reports        |
| Regressions      |                                            |
| Reports          |                                            |
|                  |                                            |
| Settings         |                                            |
+------------------+--------------------------------------------+
~~~

Use a persistent sidebar around 232 px wide on desktop. Keep the main area flexible. Use a compact top bar for breadcrumbs and account controls. Place repository and branch selection near the top. Collapse the sidebar on narrow screens and use a navigation drawer.

### Navigation

| Destination | Purpose |
|---|---|
| Overview | Latest analysis, recent commits and actionable changes |
| Commits | Searchable history and commit details |
| Findings | Filtered functional and maintainability findings |
| Regressions | Observed test transitions and candidate origins |
| Reports | Time-based summaries and developer reports |
| Settings | Repository monitoring and preferences |

Preserve selected repository, branch and filters in the URL where practical. Provide breadcrumbs and direct links to individual findings and commits.

### VS Code extension

Use the native Activity Bar, tree views, commands and webviews where appropriate. Follow the user's VS Code theme through theme tokens. Provide sections for current repository, recent analysis, findings and regressions. Use editor diagnostics only for findings with a valid location in the current revision. Mark stale findings and offer a refresh. Open detailed explanations in a focused panel or the dashboard.

## 4. Visual system

### Typography

Use Geist Sans for the web interface and Geist Mono for commit hashes, paths and code. Provide system fallbacks. In VS Code, inherit the editor and UI fonts where possible.

| Role | Proposed size | Use |
|---|---|---|
| Page title | 24–28 px | Main screen heading |
| Section title | 16–18 px | Content sections |
| Body | 14 px | Standard text and table content |
| Secondary | 12–13 px | Metadata and labels |
| Code | 13 px | Paths, hashes and code snippets |

Use medium weights for hierarchy. Use tabular numerals for comparable metrics. Keep long text readable with sensible line lengths.

### Color and surfaces

Define semantic tokens for background, surface, text, muted text, border, focus, accent, success, warning and error. Start with neutral white and near-black surfaces in light mode, and layered charcoal surfaces in dark mode. Use one accent for selected controls and links. Reserve status colors for meaning and pair them with text or icons. Validate contrast in both themes.

### Spacing and shape

Use a 4 px spacing scale with common gaps of 8, 12, 16, 24 and 32 px. Prefer 6–8 px control radii and subtle borders. Use larger radii selectively for dialogs. Reserve shadows for floating menus and overlays.

### Components

Build consistent buttons, inputs, select menus, tabs, tables, badges, tooltips, dialogs, code viewers and empty states. Primary actions use solid high-contrast styling. Secondary actions use borders or quiet text. Show visible keyboard focus and disabled or pending states.

## 5. Screen specifications

### Repository overview

Show repository name, branch and last analysis time. Place the latest analysis status and a short change summary first. Below it, show recent commits and open findings in compact rows. Add a small trend chart only when enough comparable historical data exists. Each metric should link to its underlying records.

### Commit history

Use a table with message, short SHA, author, time and analysis status. Support search, branch selection and pagination. Clicking a row opens commit details. Copying a SHA is a separate accessible action.

### Commit details

Show the message and full metadata, changed-file list, test summary and findings. Use tabs for Changes, Findings, Tests and Explanation when content is substantial. Provide a readable diff with line numbers and explicit addition and deletion markers. Link findings to the relevant code location.

### Findings

Provide filters for category, priority, confidence and review status. Display title, file path, location and evidence summary. A detail panel contains observed behavior, likely explanation, relevant commits and suggested action. Offer confirm and dismiss actions with clear feedback. Keep inferred issues labeled as potential findings.

### Regressions and origins

Show baseline and current commit together. List tests that changed from passing to failing and distinguish unavailable or skipped tests. Present candidate introducing commits with reasons and confidence. Let users inspect each candidate's changes. Display a clear uncertainty state when evidence is insufficient.

### Reports

Offer a date range, branch filter and report selection. Show trends alongside the underlying counts and links to commits. Explain how each metric is calculated. Avoid ranking developers by raw issue counts.

### Settings

Group repository monitoring, analysis preferences and notification preferences. Make changes explicit and show save status. Confirm destructive actions such as disconnecting a repository and explain their effects.

### VS Code detail view

Show finding title, file location, evidence and suggested action. Provide commands to open the file, refresh results and open the dashboard. Avoid duplicating the full dashboard inside a webview.

## 6. Interaction states

| State | Expected behavior |
|---|---|
| Loading | Use stable skeletons matching the final layout. |
| No repository | Explain connection and offer a connect action. |
| No findings | State the analyzed scope and whether analysis completed. |
| Analysis running | Show current stage and last update. |
| Partial results | Show available results and explain missing inputs. |
| Failure | Give a plain-language reason and a retry or recovery action. |
| Stale data | Show the analyzed revision and offer refresh. |
| Saved | Confirm changes inline without blocking navigation. |

Use dialogs for consequential actions. Prefer inline validation for forms. Support keyboard navigation, Escape to close overlays and focus restoration after dialogs.

## 7. Responsive and accessible behavior

Design for desktop first, with usable tablet and mobile layouts. On small screens, stack content and allow horizontal scrolling for code and tables when necessary. Keep critical actions reachable. Use semantic landmarks, descriptive labels, accessible names for icon buttons and visible focus indicators. Announce asynchronous status changes appropriately. Never rely on color alone.

## 8. Data and integration boundaries

The FastAPI backend supplies repository, commit, analysis, finding, test and report data. The analysis engine produces results and evidence. PostgreSQL stores durable history. The dashboard and VS Code extension consume the same underlying records through application interfaces. Display loading, partial and failed states from actual response status. Do not fabricate progress percentages.

## 9. Design handoff and acceptance

- Build the application shell and repository overview first.
- Design commit details and finding details using realistic sample data.
- Cover empty, loading, partial, failure and dark-mode states.
- Verify keyboard navigation, focus, contrast and responsive layouts.
- Check that every finding links to its analyzed revision and evidence.
- Review the extension inside light and dark VS Code themes.
- Test a complete journey from new commit to finding review.

## 10. References

- [Vercel Web Interface Guidelines](https://vercel.com/design/guidelines)
- [Geist Design System](https://vercel.com/geist/introduction)
- [Geist typography](https://vercel.com/font)

The specific layout, sizes and component choices in this document are proposed product decisions informed by these references.
