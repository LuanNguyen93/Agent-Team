# Stack profile: React Native / Expo

Applies when `package.json` lists `expo` or `react-native`. Such a package also
lists `react`: use this profile for it, not `react-next-ts`.

## Gates

Take each command from the project's `package.json` scripts and CI. The ones
below are what those scripts usually call.

| Gate | Typical command | Notes |
|---|---|---|
| typecheck | `tsc --noEmit` | Usually a `typecheck` script. Without one, there is no type gate — say so. |
| lint | `eslint .` | |
| dependency audit | `npm audit --audit-level=high` | match the lockfile, as in `react-next-ts` |
| test | `jest` | Runs without a device, so it does not prove layout (`ui-layout`, Tests). |

A native build is slow and needs the platform SDK, so it stays out of the
blocking chain unless the project puts it there. Running the app belongs to
verification — see `app-verify`.

## Conventions to detect and follow

- **Expo or bare React Native**, and whether `android/` and `ios/` are committed
  or generated. Never hand-edit a generated native directory.
- **Navigation**: Expo Router, React Navigation, or another. Read which one
  before adding a screen.
- **Styling**: `StyleSheet`, a utility-class library, or a component kit with a
  theme. Extend what is there.
- **Package manager**: from the lockfile.
- **Targets**: which of iOS, Android and web the app ships to.
- **Test location**: colocated or `__tests__/`. Follow the existing one.

## Skills that apply

- `ui-layout` — narrowest width, real content, and the render before reporting
- `app-verify` — driving the real app; `browser-verify` only for a web target
- `react-performance` — re-renders and hook dependencies; its Next.js rules do
  not apply
- `design-intelligence` — tokens, hierarchy, spacing scale, measured contrast
- `security-discipline` — secrets, the dependency audit gate, the abuse surface.

## Things to check in review on this stack

- **Layout**: the React Native column of `ui-layout`, What breaks.
- **A listener, timer or subscription with no cleanup** in its effect.
- **A list that can grow, built with `.map` inside a `ScrollView`** — use
  `FlatList` or the project's virtualised list, or every row is built at once.
- **A platform branch (`Platform.OS`, `*.ios.tsx`) run on one platform only** —
  say which one was not run.
- **Secrets in the app bundle.** Everything shipped to a device is readable,
  including environment values inlined at build time.
