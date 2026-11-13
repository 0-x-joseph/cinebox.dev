# Styling and CSS preload report

Source inspection: 13 November 2026. The route-prefetch fix below has been implemented. Stylesheets are preserved. Browser behavior in the supplied report was not independently reproduced.

## Implemented fix

- `components/ui/app-link.tsx` wraps Next.js Link with `prefetch = false`, preserving its props, ref, and client-side navigation. An explicit `prefetch` prop can override the default.
- All 37 components that imported Next.js Link now import this wrapper. Existing `prefetch={false}` props are still valid. Previously, navigation links disabled prefetch but page links and cards could still prefetch their destination stylesheets.
- `components/media/community-rating.tsx` now owns `CommunityRating`, without importing `top-rated.module.css`. `media-details.tsx` imports it directly. `community-ratings.tsx` retains `TopRatedTitles` and its CSS Module.
- Automatic Link prefetching is disabled by default throughout the current app. Navigation can take longer because destination assets are requested on click. Other browser/framework preload mechanisms can still produce warnings.
- Docker serves a production build baked into the image. Apply these changes with `docker compose up -d --build front-end`, then reload the browser and clear previous console messages. A browser refresh alone does not rebuild that image.

## Conclusion

Keep the existing CSS while diagnosing the preload warning. Tailwind generates CSS too; converting components to Tailwind does not guarantee the warning disappears. Removing CSS imports without translating their rules changes the design; deleting imported files also breaks the build.

The inspected source contains **38 local CSS files: 31 CSS Modules and 7 other stylesheets**. The inventory below lists direct importers, not every route that transitively includes a component. A file with no direct importer is not automatically unused: check global selectors, runtime class names, and component reachability.

## Tailwind setup

- `package.json`: Tailwind 4 and `@tailwindcss/postcss`.
- `postcss.config.mjs`: enables the Tailwind PostCSS plugin.
- `app/globals.css:1`: imports Tailwind; also defines theme tokens, dark mode, base rules and navigation sizing.
- `app/layout.tsx:3`: imports globals.css for the application.
- `app/shadcn-utilities.css`: supplies custom Tailwind variants, utilities and animations.

## All local stylesheets and direct importers

| Stylesheet | Direct importers |
| --- | --- |
| [app/globals.css](app/globals.css) | [app/layout.tsx](app/layout.tsx#L3) |
| [app/login/login.module.css](app/login/login.module.css) | [components/auth/auth-experience.tsx](components/auth/auth-experience.tsx#L34) |
| [app/shadcn-utilities.css](app/shadcn-utilities.css) | [app/globals.css](app/globals.css#L4) |
| [components/chat/chat.module.css](components/chat/chat.module.css) | [components/chat/chat-provider.tsx](components/chat/chat-provider.tsx#L8)<br>[components/chat/chat-workspace.tsx](components/chat/chat-workspace.tsx#L22) |
| [components/chat/response.module.css](components/chat/response.module.css) | [components/StreamingText.tsx](components/StreamingText.tsx#L12)<br>[components/ThinkingState.tsx](components/ThinkingState.tsx#L5)<br>[components/chat/movie-poster.tsx](components/chat/movie-poster.tsx#L7) |
| [components/discover/accordion-gallery.module.css](components/discover/accordion-gallery.module.css) | [components/discover/accordion-gallery.tsx](components/discover/accordion-gallery.tsx#L14) |
| [components/discover/circular-gallery.module.css](components/discover/circular-gallery.module.css) | [components/discover/circular-gallery.tsx](components/discover/circular-gallery.tsx#L7) |
| [components/discover/depth-carousel.css](components/discover/depth-carousel.css) | [app/globals.css](app/globals.css#L5) |
| [components/discover/media-masonry.css](components/discover/media-masonry.css) | [app/globals.css](app/globals.css#L6) |
| [components/discover/scroll-stack.module.css](components/discover/scroll-stack.module.css) | [components/discover/scroll-stack.tsx](components/discover/scroll-stack.tsx#L6) |
| [components/discover/staggered-genre-menu.css](components/discover/staggered-genre-menu.css) | [app/globals.css](app/globals.css#L7) |
| [components/for-you/for-you-experience.module.css](components/for-you/for-you-experience.module.css) | [components/for-you/for-you-experience.tsx](components/for-you/for-you-experience.tsx#L26) |
| [components/home/discovery-sections.module.css](components/home/discovery-sections.module.css) | [components/home/discovery-sections.tsx](components/home/discovery-sections.tsx#L17) |
| [components/home/for-you.module.css](components/home/for-you.module.css) | [components/home/for-you.tsx](components/home/for-you.tsx#L12) |
| [components/home/home-dashboard.module.css](components/home/home-dashboard.module.css) | [components/home/home-dashboard.tsx](components/home/home-dashboard.tsx#L14) |
| [components/home/movie-magic-bento.module.css](components/home/movie-magic-bento.module.css) | [components/home/movie-magic-bento.tsx](components/home/movie-magic-bento.tsx#L9) |
| [components/home/scroll-expand.module.css](components/home/scroll-expand.module.css) | [components/home/scroll-expand.tsx](components/home/scroll-expand.tsx#L6) |
| [components/home/trending-rail.module.css](components/home/trending-rail.module.css) | [components/home/trending-rail.tsx](components/home/trending-rail.tsx#L8) |
| [components/landing/cinebox-intro.module.css](components/landing/cinebox-intro.module.css) | No direct import found in inspected source |
| [components/landing/drift-wall.module.css](components/landing/drift-wall.module.css) | [components/landing/drift-wall.tsx](components/landing/drift-wall.tsx#L16) |
| [components/landing/option-wheel.module.css](components/landing/option-wheel.module.css) | [components/landing/option-wheel.tsx](components/landing/option-wheel.tsx#L7) |
| [components/landing/particle-text.css](components/landing/particle-text.css) | [components/landing/ParticleText.jsx](components/landing/ParticleText.jsx#L3) |
| [components/landing/specular-button.module.css](components/landing/specular-button.module.css) | [components/landing/specular-button.tsx](components/landing/specular-button.tsx#L15) |
| [components/landing/stroke-text.module.css](components/landing/stroke-text.module.css) | [components/landing/stroke-text.tsx](components/landing/stroke-text.tsx#L15) |
| [components/media/media-discussion.module.css](components/media/media-discussion.module.css) | [components/media/media-discussion.tsx](components/media/media-discussion.tsx#L17)<br>[components/media/post-composer.tsx](components/media/post-composer.tsx#L12)<br>[components/media/post-thread.tsx](components/media/post-thread.tsx#L27) |
| [components/media/top-rated.module.css](components/media/top-rated.module.css) | [components/media/community-ratings.tsx](components/media/community-ratings.tsx#L7) |
| [components/messaging/messaging.module.css](components/messaging/messaging.module.css) | [components/messaging/messaging-experience.tsx](components/messaging/messaging-experience.tsx#L35) |
| [components/profile/analytics.module.css](components/profile/analytics.module.css) | [components/profile/profile-analytics.tsx](components/profile/profile-analytics.tsx#L27) |
| [components/profile/profile.module.css](components/profile/profile.module.css) | [components/profile/data-exports.tsx](components/profile/data-exports.tsx#L7)<br>[components/profile/profile-editor.tsx](components/profile/profile-editor.tsx#L12)<br>[components/profile/profile-page.tsx](components/profile/profile-page.tsx#L28) |
| [components/profile/social-profile.module.css](components/profile/social-profile.module.css) | [components/profile/public-profile-content.tsx](components/profile/public-profile-content.tsx#L13)<br>[components/profile/social-profile.tsx](components/profile/social-profile.tsx#L24) |
| [components/ui/airplane-window-gallery.module.css](components/ui/airplane-window-gallery.module.css) | [components/ui/airplane-window-gallery.tsx](components/ui/airplane-window-gallery.tsx#L8) |
| [components/ui/card-fan-carousel.module.css](components/ui/card-fan-carousel.module.css) | [components/ui/card-fan-carousel.tsx](components/ui/card-fan-carousel.tsx#L6) |
| [components/ui/carousel-card.module.css](components/ui/carousel-card.module.css) | [components/ui/carousel-card.tsx](components/ui/carousel-card.tsx#L9) |
| [components/ui/grid-motion.module.css](components/ui/grid-motion.module.css) | [components/ui/grid-motion.tsx](components/ui/grid-motion.tsx#L6) |
| [components/ui/scroll-morph-hero.module.css](components/ui/scroll-morph-hero.module.css) | [components/ui/scroll-morph-hero.tsx](components/ui/scroll-morph-hero.tsx#L8) |
| [components/ui/skiper49.module.css](components/ui/skiper49.module.css) | [components/ui/skiper49.tsx](components/ui/skiper49.tsx#L10) |
| [components/watchlist/watchlist.module.css](components/watchlist/watchlist.module.css) | [components/watchlist/add-titles.tsx](components/watchlist/add-titles.tsx#L13)<br>[components/watchlist/dialog.tsx](components/watchlist/dialog.tsx#L5)<br>[components/watchlist/list-form.tsx](components/watchlist/list-form.tsx#L15)<br>[components/watchlist/media-actions.tsx](components/watchlist/media-actions.tsx#L14)<br>[components/watchlist/media-collections.tsx](components/watchlist/media-collections.tsx#L10)<br>[components/watchlist/save-dialog.tsx](components/watchlist/save-dialog.tsx#L14)<br>[components/watchlist/status-select.tsx](components/watchlist/status-select.tsx#L2)<br>[components/watchlist/watchlist-artwork.tsx](components/watchlist/watchlist-artwork.tsx#L9)<br>[components/watchlist/watchlist-detail.tsx](components/watchlist/watchlist-detail.tsx#L41)<br>[components/watchlist/watchlist-library.tsx](components/watchlist/watchlist-library.tsx#L15) |
| [transitions/error-state-shake.css](transitions/error-state-shake.css) | [app/globals.css](app/globals.css#L3) |

## Where Tailwind utilities appear

The following is a static evidence index: each row shows one source line containing a recognizable utility token inside a string. It includes class strings used by `className`, `cn`, and `cva`. This is not a compiler-level classification or an exhaustive count of every utility. Dynamic classes and inherited component styles can require following imports. CSS Module importers above can also use Tailwind.

| Source | Example utility |
| --- | --- |
| [app/layout.tsx](app/layout.tsx#L37) | `antialiased` |
| [components/auth/auth-experience.tsx](components/auth/auth-experience.tsx#L470) | `grid` |
| [components/auth/auth-field.tsx](components/auth/auth-field.tsx#L36) | `grid` |
| [components/auth/provider-icon.tsx](components/auth/provider-icon.tsx#L6) | `text-lg` |
| [components/chat/chat-workspace.tsx](components/chat/chat-workspace.tsx#L185) | `mb-6` |
| [components/discover/discover-experience.tsx](components/discover/discover-experience.tsx#L292) | `min-h-screen` |
| [components/home/discovery-sections.tsx](components/home/discovery-sections.tsx#L159) | `sr-only` |
| [components/home/home-dashboard.tsx](components/home/home-dashboard.tsx#L78) | `bg-[#090d0e]` |
| [components/home/home-experience.tsx](components/home/home-experience.tsx#L119) | `min-h-screen` |
| [components/home/scroll-expand.tsx](components/home/scroll-expand.tsx#L186) | `bg-[#0b0d10]` |
| [components/landing/movie-type-wheel.tsx](components/landing/movie-type-wheel.tsx#L16) | `mb-6` |
| [components/legal/legal-page.tsx](components/legal/legal-page.tsx#L15) | `min-h-[70dvh]` |
| [components/media/community-rating.tsx](components/media/community-rating.tsx#L35) | `border-b` |
| [components/media/media-details.tsx](components/media/media-details.tsx#L59) | `min-h-screen` |
| [components/media/media-discussion.tsx](components/media/media-discussion.tsx#L162) | `flex` |
| [components/media/media-extras.tsx](components/media/media-extras.tsx#L12) | `text-xs` |
| [components/media/media-recommendations.tsx](components/media/media-recommendations.tsx#L60) | `text-xs` |
| [components/media/personal-rating.tsx](components/media/personal-rating.tsx#L99) | `py-5` |
| [components/media/post-composer.tsx](components/media/post-composer.tsx#L106) | `sr-only` |
| [components/media/post-thread.tsx](components/media/post-thread.tsx#L107) | `flex` |
| [components/messaging/messaging-experience.tsx](components/messaging/messaging-experience.tsx#L792) | `sr-only` |
| [components/mode-toggle.tsx](components/mode-toggle.tsx#L24) | `sr-only` |
| [components/navigation/app-navigation.tsx](components/navigation/app-navigation.tsx#L196) | `bg-[#080c0d]/95` |
| [components/navigation/notifications.tsx](components/navigation/notifications.tsx#L130) | `grid` |
| [components/navigation/profile-menu.tsx](components/navigation/profile-menu.tsx#L51) | `grid` |
| [components/navigation/site-footer.tsx](components/navigation/site-footer.tsx#L5) | `bg-[#080c0d]` |
| [components/profile/account-security.tsx](components/profile/account-security.tsx#L131) | `grid` |
| [components/profile/block-controls.tsx](components/profile/block-controls.tsx#L64) | `space-y-2` |
| [components/profile/change-password.tsx](components/profile/change-password.tsx#L49) | `mt-8` |
| [components/profile/data-exports.tsx](components/profile/data-exports.tsx#L77) | `text-sm` |
| [components/profile/my-posts.tsx](components/profile/my-posts.tsx#L39) | `space-y-5` |
| [components/profile/my-ratings.tsx](components/profile/my-ratings.tsx#L138) | `space-y-6` |
| [components/profile/profile-editor.tsx](components/profile/profile-editor.tsx#L166) | `sr-only` |
| [components/profile/profile-page.tsx](components/profile/profile-page.tsx#L106) | `mb-4` |
| [components/ui/ai-messages.tsx](components/ui/ai-messages.tsx#L31) | `min-h-0` |
| [components/ui/alert.tsx](components/ui/alert.tsx#L6) | `grid` |
| [components/ui/button.tsx](components/ui/button.tsx#L7) | `inline-flex` |
| [components/ui/card-fan-carousel.tsx](components/ui/card-fan-carousel.tsx#L76) | `flex` |
| [components/ui/card.tsx](components/ui/card.tsx#L15) | `flex` |
| [components/ui/chart.tsx](components/ui/chart.tsx#L65) | `flex` |
| [components/ui/components-primitives-avatar.tsx](components/ui/components-primitives-avatar.tsx#L171) | `gap-1.5` |
| [components/ui/dropdown-menu.tsx](components/ui/dropdown-menu.tsx#L42) | `rounded-lg` |
| [components/ui/feedback-alert.tsx](components/ui/feedback-alert.tsx#L48) | `flex` |
| [components/ui/gooey-dock.tsx](components/ui/gooey-dock.tsx#L33) | `flex` |
| [components/ui/input.tsx](components/ui/input.tsx#L9) | `flex` |
| [components/ui/popover.tsx](components/ui/popover.tsx#L26) | `rounded-lg` |
| [components/ui/sign-in-1.tsx](components/ui/sign-in-1.tsx#L50) | `flex` |
| [components/ui/textarea.tsx](components/ui/textarea.tsx#L9) | `flex` |
| [components/ui/tooltip.tsx](components/ui/tooltip.tsx#L21) | `rounded-md` |
| [components/watchlist/media-collections.tsx](components/watchlist/media-collections.tsx#L44) | `mt-12` |
| [components/watchlist/status-select.tsx](components/watchlist/status-select.tsx#L14) | `grid` |

## Mixed styling examples

- `components/profile/profile-page.tsx:90` uses `styles.page` from `profile.module.css`; line 106 uses Tailwind `mx-6 mb-4`.
- `components/media/community-rating.tsx` uses Tailwind for `CommunityRating`; `community-ratings.tsx` uses `top-rated.module.css` for `TopRatedTitles`.
- `components/media/media-details.tsx:59` uses Tailwind directly, but its child components also bring CSS Modules.
- `components/ui/button.tsx` defines Tailwind variants with `cva`.
- `components/discover/media-masonry.tsx` uses named global CSS classes plus inline styles for dynamic dimensions and positioning.

## Other CSS sources

- `components/ui/skiper49.tsx:7–9` imports Swiper core, coverflow and pagination CSS from its dependency.
- `components/ui/chart.tsx` injects a style element for chart colors.
- `components/ui/components-primitives-avatar.tsx` injects animation keyframes.
- Inline `style` props also supply dynamic CSS values; removing local CSS files would not remove these.

## Warning diagnosis and fix

The screenshot says a CSS resource was preloaded but not consumed shortly after page load. It does not establish a failed stylesheet request. The supplied report attributes this to Next.js route prefetching; the original source had the following shared import chain, now separated by the fix:

```text
media-details.tsx
  -> community-ratings.tsx (CommunityRating)
      -> top-rated.module.css

watchlist/media-actions.tsx
  -> watchlist.module.css
```

The chunk name in the screenshot differs from the supplied report. A current Network/Elements inspection is needed to map that exact chunk; generated names can change between builds.

Diagnostic approach (the code changes described below are now implemented above):

1. Keep both styling systems. If layout and navigation work, this warning alone does not require a styling rewrite. Prefetch can still consume bandwidth for routes the user never opens.
2. The implemented split moves `CommunityRating` into a separate file without the `top-rated.module.css` import and updates `media-details.tsx`. This narrows the dependency graph; it does not promise zero warnings.
3. The shared `AppLink` now supplies `prefetch={false}` by default to all existing links, including profile links and home discovery/media cards. Disabling prefetch can increase navigation latency. Future direct imports of `next/link`, or explicit prefetch overrides, could reintroduce prefetch.
4. Rebuild/restart the production app and repeat the same navigation with DevTools Network and Elements open. Identify any remaining unused CSS preload before making further changes.

Disabling Link prefetch does not guarantee removal of warnings caused by other preload mechanisms. Do not move every stylesheet into the root layout solely to silence the console.

## If you want Tailwind-only components

Migrate one component at a time: translate selectors, responsive rules, hover/focus states, pseudo-elements and animations; check all callers and visual states; then remove that component’s CSS import and file. Keep Tailwind’s CSS entry point and necessary theme definitions. Complex animations may still benefit from custom CSS.

## References

- [Next.js Link prefetch](https://nextjs.org/docs/app/api-reference/components/link#prefetch)
- [Next.js prefetching guide](https://nextjs.org/docs/app/guides/prefetching)
- [Tailwind theme variables](https://tailwindcss.com/docs/theme)
