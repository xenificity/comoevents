/* CoMo Events web app. A browser twin of the iPhone app: same feed, same filters, same look.
   No build step, no account, no analytics. Reads ../events.json (copied from feed/ by the
   workflow) with the raw GitHub copy as fallback. Favorites and profile live in localStorage.
   Map: MapLibre GL on OpenFreeMap's "liberty" style (free, no key) with pitch and 3D buildings. */
(function () {
  "use strict";

  var FEED = ["events.json", "https://raw.githubusercontent.com/xenificity/comoevents/main/feed/events.json"];
  var STYLES = { light: "https://tiles.openfreemap.org/styles/liberty", dark: "https://tiles.openfreemap.org/styles/dark" };
  // Theme: light unless the visitor turns dark mode on with the top-right moon button (remembered).
  // <head> sets data-theme before first paint; this keeps it in step.
  function savedTheme() { try { return localStorage.getItem("theme"); } catch (e) { return null; } }
  function currentTheme() { return savedTheme() === "dark" ? "dark" : "light"; }
  var STYLE = STYLES[currentTheme()];
  var INSTALL = "get/?c=webapp";
  function track(path, title) { try { if (window.CE_track) window.CE_track(path, title); } catch (_) {} }
  function siteRoot() { return location.origin + location.pathname.replace(/(app\/)?[^/]*$/, ""); }   // the folder the app is served from: comoevent.com/ or github.io/comoevents/
  var CENTER = [-92.3300, 38.9480];

  // SF-Symbol-like glyphs (Material paths, 24x24).
  var ICONS = {
    moon: "M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z",
    sun: "M12 7c-2.76 0-5 2.24-5 5s2.24 5 5 5 5-2.24 5-5-2.24-5-5-5zM2 13h2c.55 0 1-.45 1-1s-.45-1-1-1H2c-.55 0-1 .45-1 1s.45 1 1 1zm18 0h2c.55 0 1-.45 1-1s-.45-1-1-1h-2c-.55 0-1 .45-1 1s.45 1 1 1zM11 2v2c0 .55.45 1 1 1s1-.45 1-1V2c0-.55-.45-1-1-1s-1 .45-1 1zm0 18v2c0 .55.45 1 1 1s1-.45 1-1v-2c0-.55-.45-1-1-1s-1 .45-1 1zM5.99 4.58a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0s.39-1.03 0-1.41L5.99 4.58zm12.37 12.37a.996.996 0 0 0-1.41 0 .996.996 0 0 0 0 1.41l1.06 1.06c.39.39 1.03.39 1.41 0a.996.996 0 0 0 0-1.41l-1.06-1.06zm1.06-10.96a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06zM7.05 18.36a.996.996 0 0 0 0-1.41.996.996 0 0 0-1.41 0l-1.06 1.06c-.39.39-.39 1.03 0 1.41s1.03.39 1.41 0l1.06-1.06z",
    party: "M14.5 2l1.1 2.4L18 5.5l-2.4 1.1L14.5 9l-1.1-2.4L11 5.5l2.4-1.1zM4 22l3-10 7 7-10 3zm15-9l.8 1.7 1.7.8-1.7.8L19 18l-.8-1.7-1.7-.8 1.7-.8z",
    music: "M12 3v10.55A4 4 0 1 0 14 17V7h4V3h-6z",
    nightlife: "M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z",
    paw: "M4.5 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zm4.5-4a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zm6 0a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zm4.5 4a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zm-2.16 2.86c-.87-1.02-1.6-1.89-2.48-2.91-.46-.54-1.05-1.08-1.75-1.32-.11-.04-.22-.07-.33-.09-.25-.04-.52-.04-.78-.04s-.53 0-.79.05c-.11.02-.22.05-.33.09-.7.24-1.28.78-1.75 1.32-.87 1.02-1.6 1.89-2.48 2.91-1.31 1.31-2.92 2.76-2.62 4.79.29 1.02 1.02 2.03 2.33 2.32.73.15 3.06-.44 5.54-.44h.18c2.48 0 4.81.58 5.54.44 1.31-.29 2.04-1.31 2.33-2.32.31-2.04-1.3-3.49-2.61-4.8z",
    food: "M11 9H9V2H7v7H5V2H3v7c0 2.12 1.66 3.84 3.75 3.97V22h2.5v-9.03C11.34 12.84 13 11.12 13 9V2h-2v7zm5-3v8h2.5v8H21V2c-2.76 0-5 2.24-5 4z",
    arts: "M12 2C6.49 2 2 6.49 2 12s4.49 10 10 10c1.38 0 2.5-1.12 2.5-2.5 0-.61-.23-1.2-.64-1.67-.08-.1-.13-.21-.13-.33 0-.28.22-.5.5-.5H16c3.31 0 6-2.69 6-6 0-4.96-4.49-9-10-9zm5.5 11c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zm-3-4c-.83 0-1.5-.67-1.5-1.5S13.67 6 14.5 6s1.5.67 1.5 1.5S15.33 9 14.5 9zM5 11.5c0-.83.67-1.5 1.5-1.5S8 10.67 8 11.5 7.33 13 6.5 13 5 12.33 5 11.5zm6-4c0 .83-.67 1.5-1.5 1.5S8 8.33 8 7.5 8.67 6 9.5 6s1.5.67 1.5 1.5z",
    sports: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2c1.3 0 2.5.3 3.6.9L12 8.3 8.4 4.9C9.5 4.3 10.7 4 12 4zM4 12c0-1.9.7-3.7 1.8-5.1L9 11v2l-3.2 4.1A7.96 7.96 0 0 1 4 12zm8 8c-1.3 0-2.5-.3-3.6-.9L12 15.7l3.6 3.4c-1.1.6-2.3.9-3.6.9zm6.2-2.9L15 13v-2l3.2-4.1A7.96 7.96 0 0 1 20 12c0 1.9-.7 3.7-1.8 5.1z",
    family: "M16 4a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM8 4a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm4 5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zM5 9h6l-1 7H9v5H7v-5H6L5 9zm8 0h6l-1 7h-1v5h-2v-5h-1l-1-7zm-2.5 4h3l-.5 4h-.5v3h-1v-3h-.5l-.5-4z",
    campus: "M12 3L1 9l11 6 9-4.91V17h2V9L12 3zm0 13.5L5 12.7V16c0 1.66 3.13 3 7 3s7-1.34 7-3v-3.3l-7 3.8z",
    religious: "M12 2c1.1 0 2 .9 2 2s-.9 2-2 2-2-.9-2-2 .9-2 2-2zm9 14v-2c-2.24 0-4.16-.96-5.6-2.68l-1.34-1.6A1.98 1.98 0 0 0 12.53 9h-1.05c-.59 0-1.15.26-1.53.72l-1.34 1.6C7.16 13.04 5.24 14 3 14v2c2.77 0 5.19-1.17 7-3.25V15l-3.88 1.55c-.67.27-1.12.93-1.12 1.66C5 19.2 5.8 20 6.79 20H9v-.5a2.5 2.5 0 0 1 2.5-2.5h3c.28 0 .5.22.5.5s-.22.5-.5.5h-3c-.83 0-1.5.67-1.5 1.5v.5h7.21c.99 0 1.79-.8 1.79-1.79 0-.73-.45-1.39-1.12-1.66L14 15v-2.25c1.81 2.08 4.23 3.25 7 3.25z",
    community: "M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z",
    sparkles: "M12 2l1.8 5.2L19 9l-5.2 1.8L12 16l-1.8-5.2L5 9l5.2-1.8zM5 16l.9 2.1L8 19l-2.1.9L5 22l-.9-2.1L2 19l2.1-.9zM19 14l.7 1.6 1.6.7-1.6.7L19 18.6l-.7-1.6-1.6-.7 1.6-.7z",
    person: "M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z",
    heart: "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
    heartO: "M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z",
    map: "M20.5 3l-.16.03L15 5.1 9 3 3.36 4.9c-.21.07-.36.25-.36.48V20.5c0 .28.22.5.5.5l.16-.03L9 18.9l6 2.1 5.64-1.9c.21-.07.36-.25.36-.48V3.5c0-.28-.22-.5-.5-.5zM15 19l-6-2.11V5l6 2.11V19z",
    pin: "M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5z",
    clock: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm.5 5v5.25l4.5 2.67-.75 1.23L11 13V7h1.5z",
    tag: "M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58s1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41s-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 7z",
    phone: "M6.62 10.79c1.44 2.83 3.76 5.14 6.59 6.59l2.2-2.2c.27-.27.67-.36 1.02-.24 1.12.37 2.33.57 3.57.57.55 0 1 .45 1 1V20c0 .55-.45 1-1 1-9.39 0-17-7.61-17-17 0-.55.45-1 1-1h3.5c.55 0 1 .45 1 1 0 1.25.2 2.45.57 3.57.11.35.03.74-.25 1.02l-2.2 2.2z",
    share: "M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92 1.61 0 2.92-1.31 2.92-2.92s-1.31-2.92-2.92-2.92z",
    calendar: "M19 4h-1V2h-2v2H8V2H6v2H5c-1.11 0-2 .9-2 2v14c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 16H5V9h14v11zM12 11h5v5h-5z",
    car: "M18.92 6.01C18.72 5.42 18.16 5 17.5 5h-11c-.66 0-1.21.42-1.42 1.01L3 12v8c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1h12v1c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-8l-2.08-5.99zM6.5 16c-.83 0-1.5-.67-1.5-1.5S5.67 13 6.5 13s1.5.67 1.5 1.5S7.33 16 6.5 16zm11 0c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zM5 11l1.5-4.5h11L19 11H5z",
    arrow: "M7 7h8.59L5.29 17.29l1.42 1.42L17 8.41V17h2V5H7z",
    list: "M3 13h2v-2H3v2zm0 4h2v-2H3v2zm0-8h2V7H3v2zm4 4h14v-2H7v2zm0 4h14v-2H7v2zM7 7v2h14V7H7z",
    search: "M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
    thumb: "M1 21h4V9H1v12zm22-11c0-1.1-.9-2-2-2h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.59C7.22 7.95 7 8.45 7 9v10c0 1.1.9 2 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-2z",
    here: "M12 8c-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4-1.79-4-4-4zm8.94 3A8.994 8.994 0 0 0 13 3.06V1h-2v2.06A8.994 8.994 0 0 0 3.06 11H1v2h2.06A8.994 8.994 0 0 0 11 20.94V23h2v-2.06A8.994 8.994 0 0 0 20.94 13H23v-2h-2.06zM12 19c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z",
    check: "M12 2l2.09 2.26 3.05-.44.44 3.05L20 9l-1.42 2.74 1.42 2.74-2.42 2.13-.44 3.05-3.05-.44L12 22l-2.09-2.26-3.05.44-.44-3.05L4 15.48l1.42-2.74L4 10l2.42-2.13.44-3.05 3.05.44L12 2zm-1.2 13.4l5.6-5.6-1.4-1.4-4.2 4.2-2-2-1.4 1.4 3.4 3.4z",
    plus: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z",
    refresh: "M17.65 6.35A7.958 7.958 0 0 0 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 12 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z",
    back: "M15.41 7.41L14 6l-6 6 6 6 1.41-1.41L10.83 12z",
    more: "M6 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm6 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm6 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    flag: "M14.4 6L14 4H5v17h2v-7h5.6l.4 2h7V6z",
    couples: "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
    mail: "M20 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 4l-8 5-8-5V6l8 5 8-5v2z",
    star: "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
    shield: "M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm-2 16l-4-4 1.41-1.41L10 14.17l6.59-6.59L18 9l-8 8z",
    lock: "M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z",
    phoneDev: "M17 1.01L7 1c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-1.99-2-1.99zM17 19H7V5h10v14z",
    sound: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 7.97v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
    explore: "M12 10.9c-.61 0-1.1.49-1.1 1.1s.49 1.1 1.1 1.1c.61 0 1.1-.49 1.1-1.1s-.49-1.1-1.1-1.1zM12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm2.19 12.19L6 18l3.81-8.19L18 6l-3.81 8.19z",
    game: "M21 6H3c-1.1 0-2 .9-2 2v8c0 1.1.9 2 2 2h18c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2zm-10 7H8v3H6v-3H3v-2h3V8h2v3h3v2zm4.5 2c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zm4-3c-.83 0-1.5-.67-1.5-1.5S18.67 9 19.5 9s1.5.67 1.5 1.5-.67 1.5-1.5 1.5z",
    tree: "M17 12h2L12 2 5.05 12H7l-3.9 6h6.92v4h3.96v-4H21z",
    cup: "M20 3H4v10c0 2.21 1.79 4 4 4h6c2.21 0 4-1.79 4-4v-3h2c1.11 0 2-.9 2-2V5c0-1.11-.89-2-2-2zm0 5h-2V5h2v3zM2 21h18v-2H2v2z",
    museum: "M4 10v7h3v-7H4zm6 0v7h3v-7h-3zM2 22h19v-3H2v3zm14-12v7h3v-7h-3zm-4.5-9L2 6v2h19V6l-9.5-5z",
    glass: "M21 5V3H3v2l8 9v5H6v2h12v-2h-5v-5l8-9zM7.43 7L5.66 5h12.69l-1.78 2H7.43z",
    bag: "M18 6h-2c0-2.21-1.79-4-4-4S8 3.79 8 6H6c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2zm-6-2c1.1 0 2 .9 2 2h-4c0-1.1.9-2 2-2zm6 16H6V8h2v2c0 .55.45 1 1 1s1-.45 1-1V8h4v2c0 .55.45 1 1 1s1-.45 1-1V8h2v12z",
    trophy: "M19 5h-2V3H7v2H5c-1.1 0-2 .9-2 2v1c0 2.55 1.92 4.63 4.39 4.94A5.01 5.01 0 0 0 11 15.9V19H7v2h10v-2h-4v-3.1a5.01 5.01 0 0 0 3.61-2.96C19.08 12.63 21 10.55 21 8V7c0-1.1-.9-2-2-2zM5 8V7h2v3.82C5.84 10.4 5 9.3 5 8zm14 0c0 1.3-.84 2.4-2 2.82V7h2v1z",
    camera: "M12 15.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM9 2L7.17 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2h-3.17L15 2H9zm3 15c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5z",
    people: "M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z"
  };
  function ic(name) { return '<i class="ic"><svg viewBox="0 0 24 24"><path d="' + ICONS[name] + '"/></svg></i>'; }

  var CATS = {
    party:     { label: "Party",     color: "var(--party)" },
    music:     { label: "Music",     color: "var(--music)" },
    nightlife: { label: "Nightlife", color: "var(--nightlife)" },
    food:      { label: "Food",      color: "var(--food)" },
    arts:      { label: "Arts",      color: "var(--arts)" },
    sports:    { label: "Sports",    color: "var(--sports)" },
    family:    { label: "Family",    color: "var(--family)" },
    campus:    { label: "Campus",    color: "var(--campus)" },
    religious: { label: "Religious", color: "var(--religious)" },
    community: { label: "Community", color: "var(--community)" }
  };
  var WINDOWS = [["now", "Now"], ["today", "Today"], ["weekend", "Weekend"], ["week", "7 days"], ["all", "All"]];
  var AUDIENCES = [["", "Everyone", "sparkles"], ["singles", "Singles", "person"], ["couples", "Couples", "couples"], ["groups", "Groups", "people"], ["family", "Family", "family"]];

  // ---------- state ----------
  var store = {
    load: function (k, d) { try { var v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    save: function (k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  };
  var state = {
    events: [], generatedAt: null, error: null,
    tab: "map", window: "today", categories: new Set(), audience: "", search: "", freeFood: false, dogs: false,
    favorites: new Set(store.load("favorites", [])),
    profile: store.load("profile", { name: "", audience: "", interests: [] }),
    sounds: store.load("sounds", true),
    selected: null, visible: [], hotspots: []
  };
  if (state.profile.audience) state.audience = state.profile.audience;

  var $ = function (id) { return document.getElementById(id); };
  var el = function (tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  // Last line of defence against source junk like "<p> $6 </p>" or "&amp;" in short text fields.
  var plain = function (s) {
    if (!s) return null;
    if (/[<&]/.test(s)) {
      // DOMParser documents are inert: no scripts run and no images load.
      var html = String(s).replace(/<br\s*\/?>|<\/p>|<\/div>|<\/li>/gi, "\n").replace(/<(script|style)[\s\S]*?<\/\1>/gi, "");
      s = new DOMParser().parseFromString(html, "text/html").body.textContent || "";
    }
    s = s.split("\n").map(function (x) { return x.replace(/\s+/g, " ").trim(); }).filter(Boolean).join("; ");
    return /^(n\/?a|none|tbd|tba|-+)?$/i.test(s) ? null : s;
  };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  // ---------- dates (mirrors TimeWindow.swift) ----------
  function parseDate(s) { return s ? new Date(s) : null; }
  function effectiveEnd(e) { return e._end || new Date(e._start.getTime() + (e.allDay ? 86400e3 : 3 * 3600e3)); }
  function isLive(e, now) { return e._start <= now && effectiveEnd(e) >= now; }
  function sameDay(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); }
  function startOfDay(d) { var x = new Date(d); x.setHours(0, 0, 0, 0); return x; }
  function weekendBounds(now) {
    var today = startOfDay(now), wd = today.getDay();
    var sat = new Date(today); sat.setDate(sat.getDate() + (wd === 0 ? -1 : 6 - wd));
    var sunEnd = new Date(sat); sunEnd.setDate(sunEnd.getDate() + 2);
    return [sat, sunEnd];
  }
  function inWindow(e, w, now) {
    var end = effectiveEnd(e);
    switch (w) {
      case "now": return end >= now && e._start <= new Date(now.getTime() + 3 * 3600e3);
      case "today": return (end >= now && sameDay(e._start, now)) || (e._start < now && end >= now);
      case "weekend": var b = weekendBounds(now); return (e._start >= b[0] && e._start < b[1]) || (e._start < b[0] && end >= b[0] && end >= now);
      case "week": return end >= now && e._start < new Date(now.getTime() + 7 * 86400e3);
      default: return end >= now;
    }
  }
  var fmtTime = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  var fmtDay = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric" });
  var fmtLong = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });
  function timeText(e) { return e.allDay ? "All day" : e.timeTBD ? "Time TBD" : fmtTime.format(e._start); }
  function whenText(e) {
    if (e.allDay || e.timeTBD) return fmtDay.format(e._start) + (e.allDay ? " · All day" : " · Time TBD");
    var s = fmtDay.format(e._start) + " · " + fmtTime.format(e._start);
    if (e._end && sameDay(e._end, e._start)) s += " – " + fmtTime.format(e._end);
    return s;
  }
  function dayHeader(d) {
    var t = startOfDay(new Date()), tm = new Date(t); tm.setDate(tm.getDate() + 1);
    if (sameDay(d, t)) return "Today"; if (sameDay(d, tm)) return "Tomorrow"; return fmtLong.format(d);
  }
  function relative(d) {
    var m = Math.round((Date.now() - d.getTime()) / 60000);
    if (m < 2) return "just now"; if (m < 60) return m + " min. ago"; var h = Math.round(m / 60);
    if (h < 24) return h + " hr. ago"; return Math.round(h / 24) + " days ago";
  }

  // ---------- events ----------
  function kinds(e) { return (e.categories && e.categories.length ? e.categories : [e.category]).filter(function (c) { return CATS[c]; }); }
  function kind(e) { return kinds(e)[0] || "community"; }
  function color(e) { return CATS[kind(e)].color; }
  function matches(e, now, opts) {
    opts = opts || {};
    if (!inWindow(e, opts.window || state.window, now)) return false;
    var aud = "audience" in opts ? opts.audience : state.audience;
    if (aud && (e.audience || []).indexOf(aud) < 0) return false;
    var cats = opts.categories || state.categories;
    if (cats.size && !kinds(e).some(function (k) { return cats.has(k); })) return false;
    if (("freeFood" in opts ? opts.freeFood : state.freeFood) && !isFreeFood(e)) return false;
    if (("dogs" in opts ? opts.dogs : state.dogs) && !isDog(e)) return false;
    return true;
  }
  /** Events that mention free food (feed tag "freefood", from feed/search.json). */
  function isFreeFood(e) { return (e.tags || []).some(function (t) { return t === "freefood" || t === "freefood~"; }); }
  /** Dog events: adoptions, pet photos, yappy hours, dog-friendly nights (feed tag "dogs"). */
  function isDog(e) { return (e.tags || []).some(function (t) { return t === "dogs" || t === "dogs~"; }); }
  function goingCount(e) { return window.Cloud && Cloud.count ? Cloud.count(e.id).going : 0; }
  /** Filtered events. With a search: ranked best first (search.js), else by start time. */
  function query(opts) {
    opts = opts || {};
    var now = new Date(), q = "search" in opts ? opts.search : state.search;
    var list = state.events.filter(function (e) { return matches(e, now, opts); });
    if (q && window.SmartSearch && SmartSearch.ready) {
      var res = SmartSearch.search(q, list, now, goingCount), t = res.parsed.time;
      var tomorrow = new Date(startOfDay(now).getTime() + 864e5);
      var out = res.map(function (x) { return x.e; }).filter(function (e) {
        if (!t) return true;
        if (t === "tomorrow") return startOfDay(e._start).getTime() === tomorrow.getTime();
        return inWindow(e, t, now);
      });
      out.parsed = res.parsed;
      return out;
    }
    if (q) list = list.filter(function (e) { return ((e.title || "") + " " + (e.venue || "")).toLowerCase().indexOf(q) >= 0; });
    return list.sort(function (a, b) { return a._start - b._start; });
  }
  /** Day by day; inside a day, happening-now first, then the best-ranked (quality + your taste + going). */
  function rankWithinDays(list) {
    var now = new Date(), S = window.SmartSearch;
    if (!S || !S.ready) return list;
    return list.map(function (e) { return { e: e, d: startOfDay(e._start).getTime(), live: isLive(e, now), r: S.baseRank(e, goingCount(e)) }; })
      .sort(function (a, b) { return a.d - b.d || (b.live - a.live) || (b.r - a.r) || (a.e._start - b.e._start); })
      .map(function (x) { return x.e; });
  }
  function favoriteEvents() { var now = new Date(); return state.events.filter(function (e) { return state.favorites.has(e.id) && effectiveEnd(e) >= now; }); }

  // ---------- sounds (same two sounds as the app, synthesised with WebAudio) ----------
  var audio;
  var wasSignedIn = null;   // the sign-in sparkle plays only on a real sign-in, not a restored session
  // A soft tick on every button, chip and card (hearts have their own save sound).
  document.addEventListener("click", function (ev) {
    var t = ev.target.closest && ev.target.closest("button, a.plink, .chip, .big, .mini, .row-ev");
    if (t && !t.closest(".heart")) playSound("tap");
  }, true);
  function playSound(name) {
    if (!state.sounds) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      if (audio.state === "suspended") audio.resume();
      // Same notes as SoundPlayer.swift: [Hz, start, length, gain].
      var notes = {
        welcome: [[523.25, 0, .55, .8], [659.25, .16, .55, .8], [783.99, .32, .7, .85], [1046.5, .5, .95, .6]],
        favorite: [[783.99, 0, .22, .9], [1046.5, .09, .3, .8]],
        tap: [[1318.5, 0, .05, .3]],
        signin: [[659.25, 0, .3, .7], [880, .08, .3, .7], [1108.7, .16, .35, .7], [1318.5, .24, .6, .6]]
      }[name] || [];
      var t0 = audio.currentTime;
      notes.forEach(function (n) {
        [1, 2, 3].forEach(function (h, i) {
          var o = audio.createOscillator(), g = audio.createGain();
          o.type = "sine"; o.frequency.value = n[0] * h;
          var peak = n[3] * [0.22, 0.055, 0.018][i];
          g.gain.setValueAtTime(0, t0 + n[1]);
          g.gain.linearRampToValueAtTime(peak, t0 + n[1] + 0.012);
          g.gain.exponentialRampToValueAtTime(0.0005, t0 + n[1] + n[2]);
          o.connect(g); g.connect(audio.destination);
          o.start(t0 + n[1]); o.stop(t0 + n[1] + n[2] + 0.05);
        });
      });
    } catch (e) {}
  }

  // ---------- shared pieces ----------
  function thumb(e, cls) {
    var t = el("div", "thumb " + (cls || ""));
    t.style.setProperty("--c", color(e));
    if (e.imageUrl) { var img = el("img"); img.loading = "lazy"; img.alt = ""; img.src = e.imageUrl; img.onerror = function () { img.remove(); t.innerHTML = ic(kind(e)); }; t.appendChild(img); }
    else t.innerHTML = ic(kind(e));
    return t;
  }
  function heartBtn(e, cls) {
    var on = state.favorites.has(e.id);
    var b = el("button", "heart " + (cls || "") + (on ? " on" : ""), ic(on ? "heart" : "heartO"));
    b.type = "button"; b.title = on ? "Remove from saved" : "Save";
    b.onclick = function (ev) { ev.stopPropagation(); toggleFav(e); b.classList.add("pop"); };
    return b;
  }
  function pills(e, now, extra) {
    // Ranked search results have no day headers, so they carry the day themselves.
    var day = showDay && !sameDay(e._start, now) ? (dayHeader(e._start) === "Tomorrow" ? "Tomorrow" : fmtDay.format(e._start)) + " · " : "";
    var h = '<span class="pill">' + esc(day + timeText(e)) + "</span>";
    if (isLive(e, now)) h += '<span class="pill live"><i></i>LIVE</span>';
    var pb = priceBadge(e);
    if (pb && extra) h += '<span class="pill soft">' + esc(pb) + "</span>";
    return h;
  }
  /** Same as Event.priceBadge (Swift): "Free", "$10", "$10–$15", "Free–$20", else the listing's short price text. */
  function dollars(v) { return v === Math.round(v) ? "$" + v : "$" + v.toFixed(2); }
  function priceRange(lo, hi) {
    if (hi <= 0) return "Free";
    var a = lo <= 0 ? "Free" : dollars(lo);
    return Math.abs(hi - lo) < 0.01 ? dollars(hi) : a + "–" + dollars(hi);
  }
  function priceBadge(e) {
    if (e.priceMin != null && e.priceMax != null) return priceRange(e.priceMin, e.priceMax);
    return e.price && e.price.length <= 16 ? e.price : null;
  }
  function attPill(e) {
    var c = window.Cloud ? Cloud.count(e.id) : { going: 0, here: 0 };
    if (!c.going && !c.here) return "";
    return '<span class="pill count' + (c.here ? " here" : "") + '">' + ic(c.here ? "here" : "thumb") + (c.going + c.here) + "</span>";
  }
  function bigCard(e, now) {
    var k = kind(e);
    var c = el("button", "big"); c.type = "button";
    c.style.setProperty("--c", CATS[k].color);
    if (e.imageUrl) { var img = el("img"); img.loading = "lazy"; img.alt = ""; img.src = e.imageUrl; img.onerror = function () { img.remove(); }; c.appendChild(img); }
    else c.appendChild(el("div", "sym", ic(k)));
    var inner = el("div", "in");
    var top = el("div", "top", pills(e, now, true) + attPill(e) + '<span class="sp"></span>');
    top.appendChild(heartBtn(e));
    inner.appendChild(top);
    var bottom = el("div", "", '<span class="pill cat">' + ic(k) + " " + CATS[k].label + "</span><h3>" + esc(e.title) + "</h3>" +
      ((e.venue || e.address) ? '<div class="where">' + ic("pin") + esc(e.venue || e.address) + "</div>" : ""));
    inner.appendChild(bottom);
    c.appendChild(inner);
    c.onclick = function () { openDetail(e); };
    return c;
  }
  function miniCard(e, now) {
    var c = el("button", "mini glass"); c.type = "button";
    c.appendChild(thumb(e));
    c.appendChild(el("div", "t", '<div class="meta">' + pills(e, now) + "</div><h4>" + esc(e.title) + "</h4>" + (e.venue ? '<div class="v">' + esc(e.venue) + "</div>" : "")));
    c.onclick = function () { focusOn(e); };
    return c;
  }
  function row(e, now) {
    var r = el("button", "row-ev"); r.type = "button";
    r.appendChild(thumb(e));
    r.appendChild(el("div", "t", '<div class="meta">' + pills(e, now, true) + "</div><h4>" + esc(e.title) + "</h4>" + ((e.venue || e.address) ? '<div class="v">' + esc(e.venue || e.address) + "</div>" : "")));
    r.appendChild(heartBtn(e, "dark"));
    r.onclick = function () { openDetail(e); };
    return r;
  }
  var showDay = false;
  function cardList(container, events, emptyText, ranked) {
    container.innerHTML = ""; showDay = !!ranked;
    if (!events.length) { container.appendChild(el("div", "empty", ic("sparkles") + emptyText)); return; }
    var now = new Date(), last = null, frag = document.createDocumentFragment();
    if (ranked) frag.appendChild(el("div", "day glass", ranked));
    events.slice(0, 300).forEach(function (e) {
      var d = startOfDay(e._start).getTime();
      if (!ranked && d !== last) { last = d; frag.appendChild(el("div", "day glass", dayHeader(e._start))); }
      frag.appendChild(bigCard(e, now));
    });
    if (events.length > 300) frag.appendChild(el("p", "feed-note", "Showing the first 300. Narrow the filters to see the rest."));
    container.appendChild(frag); showDay = false;
  }

  // ---------- controls ----------
  function segButtons(container, items, current, onPick, withIcon) {
    container.innerHTML = "";
    items.forEach(function (p) {
      var b = el("button", p[0] === current ? "on" : "", (withIcon && p[2] ? ic(p[2]) : "") + "<span>" + p[1] + "</span>");
      b.type = "button"; b.onclick = function () { onPick(p[0]); };
      container.appendChild(b);
    });
  }
  function chipRow(container, legend) {
    container.innerHTML = "";
    if (legend && window.CoMoV2) container.appendChild(CoMoV2.placesChip());
    var ff = el("button", "chip glass freefood" + (state.freeFood ? " on" : ""), '<span class="dot">' + ic("food") + "</span>Free food");
    ff.type = "button"; ff.style.setProperty("--c", "var(--food)"); ff.title = "Events that mention free food";
    ff.onclick = function () { state.freeFood = !state.freeFood; if (state.freeFood) track("click/free-food"); renderControls(); recompute(); };
    container.appendChild(ff);
    var dg = el("button", "chip glass dogs" + (state.dogs ? " on" : ""), '<span class="dot">' + ic("paw") + "</span>Dogs");
    dg.type = "button"; dg.style.setProperty("--c", "var(--dog)"); dg.title = "Dog events: adoptions, pet photos, dog-friendly nights";
    dg.onclick = function () { state.dogs = !state.dogs; if (state.dogs) track("click/dogs"); renderControls(); recompute(); };
    container.appendChild(dg);
    Object.keys(CATS).forEach(function (k) {
      var on = state.categories.has(k);
      var b = el("button", "chip glass" + (on ? " on" : "") + (state.categories.size && !on ? " dim" : ""), '<span class="dot">' + ic(k) + "</span>" + CATS[k].label);
      b.type = "button"; b.style.setProperty("--c", CATS[k].color);
      b.onclick = function () { if (on) state.categories.delete(k); else state.categories.add(k); renderControls(); recompute(); };
      container.appendChild(b);
    });
  }
  function renderControls() {
    segButtons($("audiences"), AUDIENCES, state.audience, function (a) { state.audience = a; renderControls(); recompute(); }, true);
    segButtons($("audiences2"), AUDIENCES, state.audience, function (a) { state.audience = a; renderControls(); recompute(); }, true);
    segButtons($("windows"), WINDOWS, state.window, function (w) { state.window = w; renderControls(); recompute(); });
    chipRow($("categories"), true); chipRow($("categories2"));
  }

  // ---------- map ----------
  var map, markers = [], meMarker;
  function initMap() {
    window.__como = state;
    map = new maplibregl.Map({ container: "map", style: STYLE, center: CENTER, zoom: 13.4, pitch: 45, bearing: -8, attributionControl: { compact: true }, maxPitch: 65 });
    map.addControl(new maplibregl.NavigationControl({ showCompass: true, visualizePitch: true }), "bottom-right");
    var geo = new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: false }, trackUserLocation: false, showUserLocation: true });
    map.addControl(geo, "bottom-right");
    map.on("style.load", addHeat);   // also after a light/dark style switch
    map.on("load", function () {
      map.on("zoomend", renderMarkers);
      map.on("rotateend", hideCrowdedNames); map.on("pitchend", hideCrowdedNames);
      renderMarkers();
    });
  }
  function addHeat() {
      if (map.getSource("heat")) return;
      // Busy-area heat: edgeless yellow-to-amber glow under the pins, below the map's labels.
      var firstLabel = (map.getStyle().layers || []).find(function (l) { return l.type === "symbol"; });
      map.addSource("heat", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({ id: "event-heat", type: "heatmap", source: "heat", maxzoom: 19, paint: {
        "heatmap-weight": 1,
        "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 11, 0.6, 15, 1.1, 18, 1.6],
        "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 11, 30, 14, 56, 17, 96],
        "heatmap-opacity": 0.75,
        "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
          0, "rgba(255,214,0,0)", 0.15, "rgba(255,214,0,0.16)", 0.4, "rgba(255,214,0,0.32)",
          0.7, "rgba(237,173,0,0.42)", 1, "rgba(255,140,0,0.52)"]
      } }, firstLabel ? firstLabel.id : undefined);
      if (state.visible.length) renderMarkers();
  }
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    var meta = document.querySelector('meta[name="theme-color"]'); if (meta) meta.content = t === "dark" ? "#0e0e11" : "#fff8d6";
    document.querySelectorAll(".theme-btn").forEach(function (b) { b.innerHTML = ic(t === "dark" ? "sun" : "moon"); b.title = t === "dark" ? "Light mode" : "Dark mode"; b.setAttribute("aria-label", b.title); });
    if (map && STYLE !== STYLES[t]) { STYLE = STYLES[t]; map.setStyle(STYLE, { diff: false }); }
  }
  function themeBtn() {
    var b = el("button", "glass circle theme-btn"); b.type = "button";
    b.onclick = function () {
      var t = currentTheme() === "dark" ? "light" : "dark";
      try { localStorage.setItem("theme", t); } catch (e) {}
      applyTheme(t); track("click/theme-" + t);
    };
    return b;
  }
  function addThemeButtons() {
    document.querySelectorAll(".page-head").forEach(function (h) { (h.querySelector(".head-actions") || h).appendChild(themeBtn()); });
    var m = themeBtn(); m.classList.add("map-theme"); $("screen-map").appendChild(m);
    applyTheme(currentTheme());
  }
  function cellDegrees() {
    // The app grows the grid cell as the camera pulls back; zoom 13.4 ≈ the app's default distance.
    var z = map ? map.getZoom() : 13.4;
    return Math.max(0.0015, 0.0015 * Math.pow(2, 15.3 - z));
  }
  /** The venue, or the street address when a source gives no venue name (same as Hotspot.placeLabel). */
  function placeLabel(e) { return e.venue || (e.address ? e.address.split(",")[0].trim() : "") || ""; }
  function placeKey(e) { return placeLabel(e).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().slice(0, 40); }
  function zoomedIn() { return map && map.getZoom() >= 14.6; }   // close enough for one named pin per venue
  function buildHotspots(list) {
    var cell = cellDegrees(), buckets = {}, byVenue = zoomedIn();
    list.forEach(function (e) {
      if (e.lat == null || e.lng == null) return;
      var key = Math.round(e.lat / cell) + "_" + Math.round(e.lng / cell) + (byVenue ? "_" + placeKey(e) : "");
      (buckets[key] = buckets[key] || []).push(e);
    });
    return Object.keys(buckets).map(function (key) {
      var evs = buckets[key].sort(function (a, b) { return a._start - b._start; }), lat = 0, lng = 0, counts = {}, keys = {};
      evs.forEach(function (e) { lat += e.lat; lng += e.lng; counts[kind(e)] = (counts[kind(e)] || 0) + 1; keys[placeKey(e)] = 1; });
      var dom = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; })[0];
      var kk = Object.keys(keys), place = kk.length === 1 && kk[0] ? placeLabel(evs[0]) : null;
      var title = place || (kk.length > 1 ? evs.length + " events nearby" : evs[0].venue || evs[0].address || (evs.length + " events"));
      return { id: key + "|" + evs.length + "|" + dom, lat: lat / evs.length, lng: lng / evs.length, events: evs, dominant: dom, title: title, place: place };
    }).sort(function (a, b) { return b.events.length - a.events.length; });
  }
  /** Busiest places first (hotspots are sorted by size): hide a name that would sit on top of one already shown. */
  function hideCrowdedNames() {
    var kept = [];
    document.querySelectorAll("#map .vname").forEach(function (t) {
      t.style.visibility = "";
      var r = t.getBoundingClientRect();
      var hit = kept.some(function (k) { return r.left < k.right + 4 && r.right > k.left - 4 && r.top < k.bottom + 2 && r.bottom > k.top - 2; });
      if (hit) t.style.visibility = "hidden"; else kept.push(r);
    });
  }
  function renderMarkers() {
    if (!map) return;
    // Seasonal stars (e.badge, e.g. 🎃 for Halloween) get their own emoji pins, clustered only with each other.
    var starred = state.visible.filter(function (e) { return e.badge; });
    state.hotspots = buildHotspots(state.visible.filter(function (e) { return !e.badge; }))
      .concat(buildHotspots(starred).map(function (h) { h.badge = h.events[0].badge; return h; }));
    var heat = map.getSource && map.getSource("heat");
    if (heat) heat.setData({ type: "FeatureCollection", features: state.visible.filter(function (e) { return e.lat != null && e.lng != null; })
      .map(function (e) { return { type: "Feature", geometry: { type: "Point", coordinates: [e.lng, e.lat] }, properties: {} }; }) });
    markers.forEach(function (m) { m.remove(); }); markers = [];
    state.hotspots.forEach(function (h) {
      var n = h.events.length, size = h.badge ? Math.min(32 + n * 0.6, 40) : Math.min(24 + n * 0.6, 32), c = CATS[h.dominant].color;
      var wrap = el("div", "pinwrap");
      wrap.style.setProperty("--c", c); wrap.style.setProperty("--s", size + "px");
      var pin = el("div", "pin" + (h.badge ? " feat" : "") + (state.selected && h.events.some(function (e) { return e.id === state.selected; }) ? " sel" : ""),
                   (h.badge ? '<span class="emo">' + esc(h.badge) + "</span>" : ic(h.dominant)) + (n > 1 ? "<b>" + (n > 99 ? "99+" : n) + "</b>" : ""));
      if (h.badge) wrap.style.zIndex = 2;
      pin.title = h.title + (n > 1 ? " · " + n + " events" : "");
      // The place's name under its pin: every venue when zoomed in, busy ones (5+) when zoomed out.
      if (h.place && (zoomedIn() || n >= 5)) { var tag = el("div", "vname"); tag.textContent = h.place; wrap.appendChild(tag); }
      pin.onclick = function (ev) { ev.stopPropagation(); if (n === 1) openDetail(h.events[0]); else openSheet(h); };
      wrap.appendChild(pin);
      if (window.Cloud && Cloud.friends.list.length) {
        var fa = Cloud.friendsAt(new Set(h.events.map(function (e) { return e.id; })));
        var all = fa.here.concat(fa.going);
        if (all.length) {
          var fb = el("div", "fbubbles");
          all.slice(0, 3).forEach(function (f, i) { fb.appendChild(el("span", i < fa.here.length ? "here" : "", esc((f.name || "?")[0].toUpperCase()))); });
          if (all.length > 3) fb.appendChild(el("span", "", "+" + (all.length - 3)));
          wrap.appendChild(fb);
        }
      }
      var m = new maplibregl.Marker({ element: wrap, anchor: "center" }).setLngLat([h.lng, h.lat]).addTo(map);
      markers.push(m);
    });
    hideCrowdedNames();
  }
  function focusOn(e) {
    state.selected = e.id;
    if (e.lat != null && e.lng != null) {
      showTab("map");
      map.flyTo({ center: [e.lng, e.lat], zoom: Math.max(map.getZoom(), 16), pitch: 45, duration: 700 });
      map.once("moveend", function () {
        renderMarkers();
        var h = state.hotspots.find(function (x) { return x.events.some(function (y) { return y.id === e.id; }); });
        if (h) { if (h.events.length === 1) openDetail(e); else openSheet(h); }
      });
    } else openDetail(e);
  }

  // ---------- map overlays ----------
  function renderMapOverlays() {
    var n = state.visible.length;
    $("count-n").textContent = n + (n === 1 ? " event" : " events");
    $("count-upd").textContent = (state.generatedAt ? " · Updated " + relative(state.generatedAt) : "") + (window.Cloud && Cloud.users && Cloud.users.total ? " · " + Cloud.users.total.toLocaleString() + " using" : "");
    $("all-n").textContent = "All " + n;
    $("nextup-label").textContent = state.override ? "Results" : state.window === "now" ? "Happening now" : "Next up";
    $("count").style.display = state.override ? "none" : "";
    var now = new Date();
    var next = state.visible.slice().sort(function (a, b) {
      var la = isLive(a, now), lb = isLive(b, now);
      if (la !== lb) return la ? -1 : 1;
      return a._start - b._start;
    }).slice(0, 12);
    var strip = $("nextup"); strip.innerHTML = "";
    next.forEach(function (e) { strip.appendChild(miniCard(e, now)); });
    $("nextup-label").parentElement.parentElement.style.display = next.length ? "" : "none";
    if (window.CoMoExtras) CoMoExtras.gameDayBanner($("gameday-map"));
  }

  // ---------- pages ----------
  function renderUpcoming() {
    var list = query({ window: "all" }), S = window.SmartSearch;
    if (state.search) {
      var p = list.parsed, got = p ? p.units.filter(function (u) { return u.concepts; }).map(function (u) { return u.label; }) : [];
      if (p && p.time) got.push({ today: "Today", tomorrow: "Tomorrow", weekend: "This weekend" }[p.time]);
      cardList($("upcoming-list"), list, "Nothing found for “" + esc(state.search) + "”. Try a simpler word, like music, church or tech.",
               "Best matches" + (got.length ? " · " + esc(got.join(" · ")) : ""));
    } else cardList($("upcoming-list"), rankWithinDays(list), "Nothing matches. Try another filter.");
    var fy = $("foryou"); fy.innerHTML = "";
    if (S && S.ready && !state.search && !state.categories.size) {
      // Best of the next 7 days for this person: quality + what they save, attend and open (+ profile interests).
      var seen = new Set(), now0 = new Date();
      var picks = query({ window: "week" }).filter(function (e) { return e._start >= now0 || isLive(e, now0); })
        .map(function (e) { return { e: e, r: S.baseRank(e, goingCount(e)) + S.personal(e) }; })
        .sort(function (a, b) { return b.r - a.r; })
        .filter(function (x) { var k = S.norm(x.e.title); if (seen.has(k)) return false; seen.add(k); return true; })
        .slice(0, 10).map(function (x) { return x.e; });
      if (picks.length) {
        var mine = S.hasTaste();
        var box = el("div", "foryou", "<h3>" + ic("sparkles") + (mine ? "For you <small>· from what you save and go to</small>" : "Popular this week") + "</h3>");
        var strip = el("div", "strip"); var now = new Date();
        picks.forEach(function (e) { var m = miniCard(e, now); m.onclick = function () { openDetail(e); }; strip.appendChild(m); });
        box.appendChild(strip); fy.appendChild(box);
      }
    }
    var note = $("feed-note"); note.hidden = !state.error; note.textContent = state.error || "";
    if (window.CoMoExtras) CoMoExtras.gameDayBanner($("gameday-up"));
  }
  function renderSaved() {
    var favs = favoriteEvents().sort(function (a, b) { return a._start - b._start; });
    cardList($("saved-list"), favs, "Tap the heart on any event and it lands here.");
    var badge = $("saved-badge"); badge.hidden = !favs.length; badge.textContent = favs.length;
  }
  function renderProfile() {
    var p = state.profile, box = $("profile"); box.innerHTML = "";
    var initials = (p.name || "").split(/\s+/).filter(Boolean).map(function (w) { return w[0].toUpperCase(); }).slice(0, 2).join("") || "☺";
    var ck = window.Cloud || {};
    var acct = ck.session && ck.acct;
    var status = ck.signedIn ? "Signed in with iCloud"
      : acct ? "Signed in with " + (acct.provider === "facebook" ? "Facebook" : "Google") + (acct.email ? " · " + acct.email : "")
      : "Not signed in · profile saved in this browser only";
    var loggedIn = !!(ck.loggedIn && ck.loggedIn());
    var users = ck.users && ck.users.total ? '<div class="users">' + ic("people") + " " + ck.users.total.toLocaleString() + (ck.users.total === 1 ? " person uses" : " people use") + " CoMo Events</div>" : "";
    // Unknown name: ask for it right in the header instead of a generic greeting.
    var head = el("div", "glass card pcard", '<div class="head"><div class="avatar' + (loggedIn ? " edit" : "") + '" title="' + (loggedIn ? "Change profile picture" : "") + '">' + esc(initials) +
      (p.avatarUrl ? '<img alt="" src="' + esc(p.avatarUrl) + '" onerror="this.remove()">' : "") + (loggedIn ? '<span class="cam">📷</span><input type="file" accept="image/*" hidden>' : "") + "</div><div>" +
      (p.name ? "<b>" + esc(p.name) + "</b>" : '<input class="askname" type="text" placeholder="What\'s your name?" autocomplete="given-name">') +
      "<small>" + status + "</small>" + users + "</div></div>");
    box.appendChild(head);
    var ask = head.querySelector(".askname");
    if (ask) ask.onchange = function () { var v = ask.value.trim(); if (v) { p.name = v; store.save("profile", p); syncFriendProfile(); syncAccount(); renderProfile(); } };
    var av = head.querySelector(".avatar.edit");
    if (av) {
      var fileIn = av.querySelector("input");
      av.onclick = function (ev) { if (ev.target !== fileIn) fileIn.click(); };
      fileIn.onchange = function () {
        var f = fileIn.files && fileIn.files[0]; if (!f) return;
        toast("Saving your picture…");
        Cloud.uploadImage(f, 600).then(function (url) { p.avatarUrl = url; store.save("profile", p); syncAccount(); renderProfile(); toast("Picture saved"); })
          .catch(function (e) { toast(e.message); });
      };
    }
    if (acct && !ck.signedIn) {
      var ac = el("div", "glass card pcard", "<h3>Your account</h3><p>Going, I'm here, friends, posting and your picture are on. Your name, picture, interests and saves follow you to any device.</p>");
      var ab = el("div", "signin-btns");
      var so = el("button", "plain", "Sign out"); so.type = "button"; so.onclick = function () { Cloud.logoutAccount(); renderProfile(); toast("Signed out"); };
      var del = el("button", "danger", "Delete my account"); del.type = "button";
      del.onclick = function () {
        if (!confirm("Delete your CoMo Events account? Your name, picture, saved events, attendance and friend profile are removed.")) return;
        Cloud.deleteAccount().then(function (msg) { if (msg) { toast(msg); return; } p.avatarUrl = null; store.save("profile", p); renderProfile(); toast("Account deleted"); });
      };
      ab.appendChild(so); ab.appendChild(del); ac.appendChild(ab); box.appendChild(ac);
    } else if (ck.available || (ck.social && (ck.social.login || []).length)) {
      var sc = el("div", "glass card pcard", ck.signedIn
        ? "<h3>iCloud</h3><p>Going, I'm here, friends and posting are on. Your name and saves stay in this browser; attendance and your friend code are public records, like in the iPhone app.</p><div id=\"ck-signout\"></div>"
        : "<h3>Sign in</h3><p>Say you're going, see friends, post events and add a profile picture. No password is shared with us.</p><div id=\"ck-signin\"></div>");
      if (!ck.signedIn && ck.social && (ck.social.login || []).length) {
        var sb = el("div", "signin-btns");
        [["google", "Continue with Google"], ["facebook", "Continue with Facebook"]].filter(function (x) { return ck.social.login.indexOf(x[0]) >= 0; }).forEach(function (x) {
          var b = el("button", x[0], x[1]); b.type = "button"; b.onclick = function () { track("click/login-" + x[0]); Cloud.loginWith(x[0]); }; sb.appendChild(b);
        });
        sc.appendChild(sb);
      }
      box.appendChild(sc);
      setTimeout(function () { try { if (window.CloudKit && CloudKit.getDefaultContainer) { var c = CloudKit.getDefaultContainer(); c.setUpAuth(); } } catch (e) {} }, 0);
    } else if (window.CK_TOKEN === "") {
      box.appendChild(el("div", "glass card pcard", "<h3>iCloud on the web</h3><p>Waiting for the CloudKit token. Until then Going, friends and posting live in the <a href=\"" + INSTALL + "\">iPhone app</a>.</p>"));
    }

    var about = el("div", "glass card pcard", "<h3>About you</h3>");
    var field = el("div", "glass capsule field"); var input = el("input"); input.placeholder = "Your name"; input.value = p.name || "";
    input.onchange = function () { p.name = input.value.trim(); store.save("profile", p); syncAccount(); renderProfile(); };
    field.appendChild(input); about.appendChild(field);
    about.appendChild(el("p", "", "I'm usually out as…"));
    var aud = el("div", "flow");
    AUDIENCES.slice(1).forEach(function (a) {
      var on = p.audience === a[0];
      var b = el("button", "chip glass" + (on ? " on" : ""), ic(a[2]) + a[1]); b.type = "button";
      b.onclick = function () { p.audience = on ? "" : a[0]; state.audience = p.audience; store.save("profile", p); renderControls(); recompute(); renderProfile(); };
      aud.appendChild(b);
    });
    about.appendChild(aud); box.appendChild(about);

    var inter = el("div", "glass card pcard", "<h3>Interests</h3><p>Pick what you're into. Upcoming gets a \"For you\" row from these.</p>");
    var flow = el("div", "flow");
    Object.keys(CATS).forEach(function (k) {
      var on = (p.interests || []).indexOf(k) >= 0;
      var b = el("button", "chip glass" + (on ? " on" : ""), '<span class="dot">' + ic(k) + "</span>" + CATS[k].label); b.type = "button"; b.style.setProperty("--c", CATS[k].color);
      b.onclick = function () { p.interests = on ? p.interests.filter(function (x) { return x !== k; }) : (p.interests || []).concat([k]); store.save("profile", p); if (!on && window.SmartSearch) SmartSearch.seedInterests([k]); renderProfile(); renderUpcoming(); };
      flow.appendChild(b);
    });
    inter.appendChild(flow);
    if (window.SmartSearch) {
      var learnNote = el("p", "", "Suggestions and search order also learn from what you save, go to and open. That stays in this browser. ");
      var rs = el("button", "linkbtn", "Reset suggestions"); rs.type = "button";
      rs.onclick = function () { SmartSearch.resetTaste(); SmartSearch.seedInterests(p.interests); renderUpcoming(); toast("Suggestions reset"); };
      learnNote.appendChild(rs); inter.appendChild(learnNote);
    }
    box.appendChild(inter);

    var sounds = el("div", "glass card pcard", "<h3>Sounds</h3>");
    var tg = el("div", "toggle", "<div><b>Chimes</b><small>A chime when you open the app, a pluck when you save, a soft tick on buttons and a sparkle when you sign in.</small></div>");
    var sw = el("button", "switch" + (state.sounds ? " on" : "")); sw.type = "button"; sw.setAttribute("aria-label", "Sounds");
    sw.onclick = function () { state.sounds = !state.sounds; store.save("sounds", state.sounds); sw.classList.toggle("on", state.sounds); if (state.sounds) playSound("favorite"); };
    tg.appendChild(sw); sounds.appendChild(tg); box.appendChild(sounds);

    var comm = el("div", "glass card pcard", "<h3>Community</h3>");
    var post = el("button", "ylink", ic("plus") + "Post an event"); post.type = "button"; post.onclick = openPost; comm.appendChild(post);
    comm.appendChild(el("p", "", "Student orgs, venues, anyone: post a public event and it's on the map and in search right away."));
    if (window.Cloud && Cloud.community.mine && Cloud.community.mine.length) {
      comm.appendChild(el("p", "mine", "Your posts: " + Cloud.community.mine.map(function (e) { return "<b>" + esc(e.title) + "</b> · " + (e.decision === false ? "removed" : "live"); }).join(" · ")));
    }
    box.appendChild(comm);

    var favs = favoriteEvents().length;
    box.appendChild(el("div", "glass card pcard savedrow", ic("heart") + "<span>" + favs + " saved event" + (favs === 1 ? "" : "s") + " coming up</span>" + ic("phoneDev")));

    if (window.CoMoV2) box.appendChild(CoMoV2.festiveCard());
    var help = el("div", "glass card pcard", "<h3>Help &amp; contact</h3>" +
      '<a class="plink" href="mailto:admin@comoevent.com?subject=CoMo%20Events%20feedback&body=What%20I%20liked%3A%0A%0AWhat%20was%20confusing%20or%20broken%3A%0A%0AEvents%20or%20places%20missing%3A%0A">' + ic("mail") + "Send feedback</a>" +
      '<a class="plink" href="https://apps.apple.com/app/id6824363992?action=write-review" target="_blank" rel="noopener">' + ic("star") + "Rate CoMo Events on the App Store</a>" +
      '<a class="plink" href="guidelines.html">' + ic("shield") + "Community guidelines</a>" +
      '<a class="plink" href="privacy.html">' + ic("lock") + "Privacy policy</a>" +
      '<a class="plink" href="' + INSTALL + '">' + ic("phoneDev") + "Get the iPhone app</a>" +
      '<a class="plink" href="features/">' + ic("star") + "Everything CoMo Events can do</a>" +
      '<a class="plink" href="about/">' + ic("sparkles") + "About CoMo Events</a>");
    box.appendChild(help);
  }

  // ---------- friends (mirrors FriendsScreen) ----------
  function socialCard(box, ck) {
    var provs = [["facebook", "Facebook friends"], ["google", "Google contacts"]].filter(function (p) { return ck.social && ck.social.providers && ck.social.providers[p[0]]; });
      if (provs.length) {
        var soc = el("div", "glass card pcard", "<h3>" + ic("people") + " Find friends you know</h3><p>Connect " + provs.map(function (p) { return p[0] === "facebook" ? "Facebook" : "your Google contacts"; }).join(" or ") + " to add friends who already use CoMo Events. We keep only a scrambled ID, never your friend list or contacts.</p>");
        provs.forEach(function (p) {
          var r = el("div", "addrow");
          var bt = el("button", "ybtn", (ck.socialConnected(p[0]) ? "Check again: " : "Connect ") + p[1]); bt.type = "button";
          bt.onclick = function () { bt.disabled = true; ck.connectSocial(p[0]).then(function (msg) { bt.disabled = false; if (msg) toast(msg); }); };
          r.appendChild(bt);
          if (ck.socialConnected(p[0])) { var dc = el("button", "glass", "Disconnect"); dc.type = "button"; dc.onclick = function () { ck.disconnectSocial(p[0]).then(function (msg) { toast(msg); renderFriends(); }); }; r.appendChild(dc); }
          soc.appendChild(r);
        });
        box.appendChild(soc);
      }
  }

  function renderFriends() {
    var box = $("friends"); box.innerHTML = "";
    var ck = window.Cloud;
    if (!ck || !ck.available) {
      box.appendChild(el("div", "glass card pcard", "<h3>Go together</h3><p>Friends needs iCloud on the web, which is waiting for its CloudKit token. In the meantime the <a href=\"" + INSTALL + "\">iPhone app</a> has it.</p>"));
      return;
    }
    if (!ck.friends.enabled) {
      var intro = el("div", "glass card pcard", "<h3>" + ic("people") + " Go together</h3><p>Turn on Friends to get a 6-letter code. Swap codes with people, and you'll see which saved events you have in common and who's going where. Sharing your own saved events is a separate switch, off by default.</p>");
      var b = el("button", "ylink", ic("sparkles") + (ck.loggedIn() ? "Turn on Friends" : "Sign in first")); b.type = "button";
      b.onclick = function () { if (!ck.loggedIn()) { showTab("profile"); return; } ck.enableFriends().then(function (msg) { if (msg) toast(msg); renderFriends(); }); };
      intro.appendChild(b);
      intro.appendChild(el("p", "", "<small>Uses your sign-in. Nothing else is shared.</small>"));
      box.appendChild(intro);
      if (ck.loggedIn()) socialCard(box, ck);
      return;
    }
    var my = el("div", "glass card pcard", "<h3>Your code</h3><div class=\"code\">" + esc(ck.friends.myCode || "······") + "</div>");
    var acts = el("div", "addrow");
    var sh = el("button", "ybtn", ic("share") + " Invite"); sh.type = "button"; sh.onclick = function () {
      var text = "I use CoMo Events to see everything happening in Columbia on one map. My friend code is " + ck.friends.myCode + ". Get it: " + siteRoot() + "get/?c=invite";
      if (navigator.share) navigator.share({ text: text }).catch(function () {}); else if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () { toast("Invite text copied"); });
    };
    var cp = el("button", "ybtn", "Copy code"); cp.type = "button"; cp.onclick = function () { if (navigator.clipboard) navigator.clipboard.writeText(ck.friends.myCode).then(function () { toast("Code copied"); }); };
    acts.appendChild(sh); acts.appendChild(cp); my.appendChild(acts);
    var tg = el("div", "toggle", "<div><b>Share my saved events with friends</b><small>Friends who have your code see what you've hearted and where you're going.</small></div>");
    var sw = el("button", "switch" + (ck.friends.share ? " on" : "")); sw.type = "button"; sw.onclick = function () { ck.setShare(!ck.friends.share); sw.classList.toggle("on", ck.friends.share); };
    tg.appendChild(sw); my.appendChild(tg); box.appendChild(my);
    socialCard(box, ck);
    var add = el("div", "glass card pcard", "<h3>Add a friend</h3>");
    var row = el("div", "addrow"); var fld = el("div", "glass capsule field"); var inp = el("input"); inp.placeholder = "Friend's code"; inp.maxLength = 6; fld.appendChild(inp);
    var go = el("button", "ybtn", "Add"); go.type = "button"; go.onclick = function () { go.disabled = true; ck.addFriend(inp.value).then(function (msg) { go.disabled = false; if (msg) toast(msg); else { inp.value = ""; toast("Friend added"); } renderFriends(); }); };
    row.appendChild(fld); row.appendChild(go); add.appendChild(row); box.appendChild(add);
    if (!ck.friends.list.length) { box.appendChild(el("div", "empty", ic("people") + "No friends yet. Add someone's code above.")); return; }
    var now = new Date();
    ck.friends.list.forEach(function (f) {
      var going = state.events.filter(function (e) { return (f.favorites.indexOf(e.id) >= 0 || f.going.indexOf(e.id) >= 0) && effectiveEnd(e) >= now; }).sort(function (a, b) { return a._start - b._start; });
      var card = el("div", "glass card pcard");
      var head = el("div", "friend", '<div class="av">' + esc((f.name || "?")[0].toUpperCase()) + '</div><div class="t"><b>' + esc(f.name) + "</b><small>" + (f.sharing ? going.length + " upcoming saved" : "Not sharing saves") + "</small></div>");
      var ac = el("div", "acts");
      var rm = el("button", "glass", "Remove"); rm.type = "button"; rm.onclick = function () { ck.removeFriend(f.id); renderFriends(); };
      var bk = el("button", "glass danger", "Block"); bk.type = "button"; bk.onclick = function () { if (confirm("Block " + f.name + "?")) { ck.blockFriend(f.id); ck.report(f, "friend profile: blocked by a user"); renderFriends(); } };
      ac.appendChild(rm); ac.appendChild(bk); head.appendChild(ac); card.appendChild(head);
      going.slice(0, 5).forEach(function (e) { card.appendChild(row(e, now)); });
      box.appendChild(card);
    });
  }

  // ---------- post an event (mirrors SubmitEventView) ----------
  function openPost() {
    if (!window.Cloud || (!Cloud.available && !Cloud.session)) { location.href = INSTALL; return; }
    if (!Cloud.loggedIn()) { toast("Sign in (Profile tab) to post."); showTab("profile"); return; }
    var f = $("post-form");
    if (!f.category.options.length) {
      Object.keys(CATS).forEach(function (k) { var o = el("option", "", CATS[k].label); o.value = k; if (k === "community") o.selected = true; f.category.appendChild(o); });
      var extra = $("post-extra"); Object.keys(CATS).forEach(function (k) {
        var b = el("button", "chip glass", '<span class="dot">' + ic(k) + "</span>" + CATS[k].label); b.type = "button"; b.style.setProperty("--c", CATS[k].color); b.dataset.cat = k;
        b.onclick = function () { b.classList.toggle("on"); }; extra.appendChild(b);
      });
    }
    var d = new Date(Date.now() + 86400e3); d.setMinutes(Math.ceil(d.getMinutes() / 30) * 30, 0, 0);
    f.start.value = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    f.submitterName.value = f.submitterName.value || state.profile.name || "";
    $("post-err").hidden = true;
    $("post").hidden = false; $("post").scrollTop = 0;
  }
  function closePost() { $("post").hidden = true; }
  function submitPost(ev) {
    track("click/post-event");
    ev.preventDefault();
    var f = $("post-form"), btn = $("post-send");
    var d = {
      title: f.title.value, category: f.category.value, extra: [...$("post-extra").querySelectorAll(".chip.on")].map(function (b) { return b.dataset.cat; }),
      start: f.start.value ? new Date(f.start.value) : null, end: f.hasEnd.checked && f.end.value ? new Date(f.end.value) : null,
      venue: f.venue.value.trim(), address: f.address.value.trim(), price: f.price.value.trim(), link: f.link.value.trim(), details: f.details.value.trim(),
      submitterName: f.submitterName.value.trim(), agreed: f.agreed.checked, photo: state.postPhoto || null
    };
    if (!d.start) { showPostError("Pick a start time."); return; }
    btn.disabled = true; btn.textContent = "Posting…";
    Cloud.submit(d).then(function (msg) {
      btn.disabled = false; btn.innerHTML = "Post";
      if (msg) { showPostError(msg); return; }
      closePost(); f.reset(); setPostPhoto(null); $("post-extra").querySelectorAll(".chip.on").forEach(function (b) { b.classList.remove("on"); });
      toast("Your event is live. It's on the map and in search now.");
      if (state.tab === "profile") renderProfile();
    });
  }
  function setPostPhoto(file) {
    state.postPhoto = file;
    var prev = $("post-photo-prev"); prev.innerHTML = ""; prev.hidden = !file;
    $("post-photo-lbl").textContent = file ? "Change photo" : "Add a photo";
    if (!file) return;
    var img = el("img"); img.alt = ""; img.src = URL.createObjectURL(file); prev.appendChild(img);
    var x = el("button", "", "×"); x.type = "button"; x.title = "Remove photo"; x.onclick = function () { setPostPhoto(null); }; prev.appendChild(x);
  }
  /** Flyer photo → form fields, read in the browser with Tesseract.js (loaded only when someone scans). */
  function scanFlyer(file) {
    if (!state.postPhoto) setPostPhoto(file);
    var hint = $("post-scan-hint"), was = hint.textContent;
    hint.textContent = "Reading the flyer… (the first scan downloads the reader, a few seconds)";
    track("click/scan-flyer");
    loadTesseract().then(function (w) { return prepForOCR(file).then(function (c) { return w.recognize(c); }); }).then(function (res) {
      // Low-confidence lines are usually artwork read as letters.
      var lines = (res.data.lines || []).filter(function (l) { return l.confidence > 55; })
        .map(function (l) { return { text: l.text.trim(), h: l.bbox.y1 - l.bbox.y0, top: l.bbox.y0 }; }).filter(function (l) { return l.text.length > 1; });
      return Cloud.venues().then(function (venues) { return parseFlyer(lines, venues || {}); });
    }).then(function (r) {
      hint.textContent = was;
      if (!r.title && !r.start && !r.venue) { showPostError("Couldn't read that flyer. Try a sharper, straight-on photo, or fill the form by hand."); return; }
      var f = $("post-form");
      if (r.title) f.title.value = r.title.slice(0, 120);
      if (r.start) f.start.value = localInput(r.start);
      if (r.end) { f.hasEnd.checked = true; $("post-end").hidden = false; f.end.value = localInput(r.end); }
      if (r.venue) { f.venue.value = r.venue; f.venue.dispatchEvent(new Event("input")); }
      if (r.address && !f.address.value) f.address.value = r.address;
      if (r.price) f.price.value = r.price;
      if (r.link && !f.link.value) f.link.value = r.link;
      if (r.details && !f.details.value) f.details.value = r.details.slice(0, 1500);
      toast("Filled from the flyer. Check the details before posting.");
    }).catch(function () { hint.textContent = was; showPostError("Couldn't read that flyer. Fill the form by hand."); });
  }
  /** Grayscale and more contrast (small photos enlarged a little): Tesseract reads stylised flyer text much better. */
  function prepForOCR(file) {
    return createImageBitmap(file).then(function (img) {
      var k = Math.min(Math.max(1, 1200 / Math.max(img.width, img.height)), 2000 / Math.max(img.width, img.height));
      var c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      var g = c.getContext("2d"); g.drawImage(img, 0, 0, c.width, c.height);
      var d = g.getImageData(0, 0, c.width, c.height), px = d.data;
      for (var i = 0; i < px.length; i += 4) {
        var y = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
        y = Math.max(0, Math.min(255, (y - 128) * 1.8 + 128));
        px[i] = px[i + 1] = px[i + 2] = y;
      }
      g.putImageData(d, 0, 0);
      return c;
    });
  }
  function localInput(d) { return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); }
  var tesseractP;
  /** One Tesseract worker, in sparse-text mode (page segmentation 11): flyers are scattered words, not paragraphs. */
  function loadTesseract() {
    return tesseractP = tesseractP || new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
      s.onload = function () { resolve(window.Tesseract); }; s.onerror = function () { reject(new Error("reader failed to load")); };
      document.head.appendChild(s);
    }).then(function (T) { return T.createWorker("eng"); }).then(function (w) {
      return w.setParameters({ tessedit_pageseg_mode: "11" }).then(function () { return w; });
    }).catch(function (e) { tesseractP = null; throw e; });
  }
  /** Same rules as FlyerScanner.swift: biggest text block = title; dates, times, place, price, link. */
  function parseFlyer(lines, venues) {
    var r = {}, full = lines.map(function (l) { return l.text; }).join("\n"), low = full.toLowerCase();
    var MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
    var fix = function (s) { return parseInt(String(s).replace(/[Oo]/g, "0").replace(/[Il|]/g, "1"), 10); };
    var now = new Date(), year = now.getFullYear(), dateText = null;
    var m = /\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+([0-3OIl|]?[0-9OIl|])(?:st|nd|rd|th)?\b(?:,?\s*(20\d\d))?/i.exec(full);
    var n = !m && /\b(1[0-2]|0?[1-9])\/([0-3]?[0-9])(?:\/(?:20)?(\d\d))?\b/.exec(full);
    if (m) { var day = fix(m[2]); if (day >= 1 && day <= 31) { r.start = new Date(m[3] ? +m[3] : year, MONTHS.indexOf(m[1].slice(0, 3).toLowerCase()), day, 12); dateText = m[0]; } }
    else if (n) { r.start = new Date(n[3] ? 2000 + +n[3] : year, +n[1] - 1, +n[2], 12); dateText = n[0]; }
    if (r.start && r.start < new Date(now.getTime() - 86400e3) && !(m && m[3])) r.start.setFullYear(r.start.getFullYear() + 1);
    if (r.start) {
      var at = function (h, mi, ap) { h = +h; var pm = /^p/i.test(ap || ""); if (pm && h < 12) h += 12; if (/^a/i.test(ap || "") && h === 12) h = 0; var d = new Date(r.start); d.setHours(h, +(mi || 0), 0, 0); return d; };
      var t = /(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:-|–|—|to)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)/i.exec(full);
      var one = !t && /\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)/i.exec(full);
      if (t) { r.start = at(t[1], t[2], t[3] || t[6]); r.end = at(t[4], t[5], t[6]); if (r.end <= r.start) r.end = new Date(r.end.getTime() + 12 * 3600e3); }
      else if (one) r.start = at(one[1], one[2], one[3]);
    }
    // title: grow from the biggest line through neighbouring big lines
    // Title candidates: real words (not "The V" or "= AE A"), not the date line, not an "at …" place line.
    var wordy = function (t2) { var w = (t2.match(/[A-Za-z]{3,}/g) || []); return w.length >= 2 || w.some(function (x) { return x.length >= 5; }); };
    var cands = lines.filter(function (l) { var t2 = l.text.toLowerCase(); return l.text.length >= 3 && wordy(l.text) && !/^(at|@)\s/i.test(l.text) && !(dateText && t2.indexOf(dateText.toLowerCase()) >= 0) && t2.indexOf("http") < 0 && t2.indexOf("www") < 0; })
      .sort(function (a, b) { return a.top - b.top; });
    if (cands.length) {
      var bi = 0; cands.forEach(function (l, i) { if (l.h > cands[bi].h) bi = i; });
      var big = cands[bi], lo = bi, hi = bi;
      var joins = function (a, b) { return b.h >= big.h * 0.45 && b.top - (a.top + a.h) < big.h * 0.6; };
      while (lo > 0 && cands[lo - 1].h >= big.h * 0.45 && joins(cands[lo - 1], cands[lo])) lo--;
      while (hi + 1 < cands.length && joins(cands[hi], cands[hi + 1])) hi++;
      var title = cands.slice(lo, hi + 1).map(function (l) { return l.text; }).join(" ");
      r.title = title;
    } else if (dateText) {   // "HALLOWEEN MARKET - OCTOBER 31ST" → "Halloween Market"
      var line = lines.filter(function (l) { return l.text.indexOf(dateText) >= 0; })[0];
      var rest = line ? line.text.replace(dateText, "").replace(/[-–—|•·:,]+/g, " ").replace(/\s+/g, " ").trim() : "";
      if (wordy(rest)) r.title = rest;
    }
    if (r.title && r.title === r.title.toUpperCase()) r.title = r.title.toLowerCase().replace(/\b\w/g, function (c) { return c.toUpperCase(); });
    r.title = r.title || "";
    // place: a known venue named anywhere, else an "at …" line
    var best = null;
    Object.keys(venues).forEach(function (name) {
      [name].concat(venues[name].aliases || []).forEach(function (a) { if (a.length >= 5 && low.indexOf(a.toLowerCase()) >= 0 && (!best || a.length > best.len)) best = { len: a.length, name: name }; });
    });
    if (best) { r.venue = best.name; if (venues[best.name].address) r.address = venues[best.name].address; }
    else { var atl = lines.filter(function (l) { return /^(at|@)\s+\S/i.test(l.text); })[0]; if (atl) r.venue = atl.text.replace(/^(at|@)\s+/i, ""); }
    var addr = /\b\d{2,5}\s+[A-Za-z0-9 .]+\b(st|street|ave|avenue|rd|road|dr|drive|blvd|ln|lane|way|ct|pkwy|hwy)\b\.?/i.exec(full);
    if (addr && !r.address) r.address = addr[0];
    if (/\bfree\b/i.test(full)) r.price = "Free"; else { var pr = /\$\s?\d+(\.\d{2})?/.exec(full); if (pr) r.price = pr[0].replace(/\s/g, ""); }
    var link = /https?:\/\/\S+|www\.\S+/i.exec(full); if (link) r.link = /^www/i.test(link[0]) ? "https://" + link[0] : link[0];
    r.details = lines.map(function (l) { return l.text; }).filter(function (t2) { return r.title.indexOf(t2) < 0; }).join(" ").slice(0, 800);
    return r;
  }
  /** Name, picture, interests and saves follow a signed-in person (Google/Facebook account, or iCloud) via our API. */
  var syncT;
  function syncAccount() {
    if (!window.Cloud || !Cloud.social || !Cloud.social.api || !(Cloud.session || Cloud.signedIn)) return;
    clearTimeout(syncT);
    syncT = setTimeout(function () {
      var p = state.profile;
      Cloud.api("/me", { profile: { displayName: p.name || "", interests: p.interests || [], audience: p.audience || "", favorites: Array.from(state.favorites), avatarUrl: p.avatarUrl || null } }, "PUT").catch(function () {});
    }, 1200);
  }
  function showPostError(msg) { var e = $("post-err"); e.textContent = msg; e.hidden = false; e.scrollIntoView({ block: "center", behavior: "smooth" }); }

  // ---------- venue sheet ----------
  function openSheet(h) {
    $("sheet-title").textContent = h.title;
    var rows = $("sheet-rows"); rows.innerHTML = "";
    // What's happening at this place, where it is, and a way to get there.
    var addr = (h.events.filter(function (e) { return e.address; })[0] || {}).address;
    var head = el("div", "placehead", "<div><b>" + h.events.length + " event" + (h.events.length === 1 ? "" : "s") + " here</b>" + (addr ? "<small>" + esc(addr) + "</small>" : "") + "</div>");
    var go = el("a", "ylink small", ic("car") + "Directions");
    go.href = "https://maps.apple.com/?daddr=" + h.lat + "," + h.lng + "&q=" + encodeURIComponent(h.place || h.title);
    go.target = "_blank"; go.rel = "noopener"; go.onclick = function () { track("click/directions"); };
    head.appendChild(go); rows.appendChild(head);
    if (window.CoMoV2) CoMoV2.sheet(h, rows, head);
    var now = new Date(), last = null;
    h.events.forEach(function (e) {
      var d = startOfDay(e._start).getTime();
      if (d !== last) { last = d; rows.appendChild(el("div", "rowh", dayHeader(e._start))); }
      rows.appendChild(row(e, now));
    });
    $("sheet").hidden = false;
  }
  function closeSheet() { $("sheet").hidden = true; }

  // ---------- detail ----------
  var miniMap;
  function openDetail(e) {
    state.selected = e.id;
    if (window.SmartSearch) SmartSearch.learn(e, 1);
    track("event/" + e.id, e.title + (e.venue ? " · " + e.venue : ""));
    history.replaceState(null, "", "?e=" + encodeURIComponent(e.id));
    var d = $("detail"), k = kind(e), now = new Date();
    d.innerHTML = ""; d.style.setProperty("--c", CATS[k].color);
    d.appendChild(el("div", "bg"));
    var inner = el("div", "inner");

    var hero = el("div", "hero");
    if (e.imageUrl) { var img = el("img"); img.alt = ""; img.src = e.imageUrl; img.onerror = function () { img.remove(); hero.insertBefore(el("div", "sym", ic(k)), hero.firstChild); }; hero.appendChild(img); }
    else hero.appendChild(el("div", "sym", ic(k)));
    var cats = kinds(e).map(function (c, i) { return '<span class="pill' + (i ? " alt" : "") + '">' + ic(c) + " " + CATS[c].label + "</span>"; }).join("");
    if (isLive(e, now)) cats += '<span class="pill live"><i></i>LIVE</span>';
    hero.appendChild(el("div", "in", '<div class="cats">' + cats + "</div><h2>" + esc(e.title) + "</h2>" + (e.organizer ? '<div class="org">' + esc(e.organizer) + "</div>" : "")));
    var nav = el("div", "nav");
    var back = el("button", "glass circle", ic("back")); back.type = "button"; back.title = "Back"; back.onclick = closeDetail;
    var more = el("button", "glass circle", ic("more")); more.type = "button"; more.title = "More";
    more.onclick = function (ev) { ev.stopPropagation(); toggleMenu(e, hero); };
    nav.appendChild(back); nav.appendChild(more); hero.appendChild(nav);
    inner.appendChild(hero);

    var body = el("div", "body");
    var facts = el("div", "glass card facts");
    facts.innerHTML = "<div>" + ic("clock") + "<span>" + esc(whenText(e)) + "</span></div>" +
      ((e.venue || e.address) ? "<div>" + ic("pin") + "<span>" + esc([e.venue, e.address].filter(Boolean).join(" · ")) + "</span></div>" : "") +
      ((e.priceMin != null && e.priceMax != null) ? "<div>" + ic("tag") + "<span><b>" + esc(priceRange(e.priceMin, e.priceMax)) + "</b>" + (e.price && e.price !== priceRange(e.priceMin, e.priceMax) ? " · " + esc(e.price) : "") + "</span></div>"
        : e.price ? "<div>" + ic("tag") + "<span>" + esc(e.price) + "</span></div>" : "") +
      (e.phone ? "<div>" + ic("phone") + '<a href="tel:' + esc(e.phone.replace(/[^\d+]/g, "")) + '">' + esc(e.phone) + "</a></div>" : "");
    body.appendChild(facts);
    if (window.CoMoV2) CoMoV2.detail(e, body, facts);

    var att = el("div", "glass card att"); body.appendChild(att); renderAttendance(att, e);
    var going = window.Cloud ? Cloud.friendsGoing(e.id) : [];
    if (going.length) body.appendChild(el("div", "glass card going-card", ic("people") + "<span>" + esc(going.map(function (f) { return f.name; }).join(", ")) + (going.length === 1 ? " is going" : " are going") + "</span>"));

    if (e.lat != null && e.lng != null) {
      var mm = el("div", "minimap"); mm.onclick = function () { window.open(directionsURL(e), "_blank", "noopener"); };
      body.appendChild(mm);
      // Built after the panel is visible, so the container has a size.
      requestAnimationFrame(function () { setTimeout(function () {
        try {
          if (miniMap) { miniMap.remove(); miniMap = null; }
          miniMap = new maplibregl.Map({ container: mm, style: STYLE, center: [e.lng, e.lat], zoom: 15.2, pitch: 30, interactive: false, attributionControl: false });
          miniMap.on("load", function () { miniMap.resize(); });
          var pw = el("div", "pinwrap"); pw.style.setProperty("--c", CATS[k].color); pw.style.setProperty("--s", "36px"); pw.appendChild(el("div", "pin", ic(k)));
          new maplibregl.Marker({ element: pw, anchor: "center" }).setLngLat([e.lng, e.lat]).addTo(miniMap);
          window.__comoMini = miniMap;
        } catch (err) {}
      }, 80); });
    }
    if (window.CoMoExtras) { var inv = el("div", "invite-slot"); body.appendChild(inv); CoMoExtras.renderInviteCard(inv, e); }
    if (e.description) body.appendChild(el("div", "glass card desc", esc(e.description)));
    if (e.audience && e.audience.length) {
      body.appendChild(el("div", "good", "Good for " + e.audience.map(function (a) { var A = AUDIENCES.find(function (x) { return x[0] === a; }); return '<span class="pill soft glass">' + (A ? ic(A[2]) : "") + cap(a) + "</span>"; }).join("")));
    }
    body.appendChild(el("div", "src", "Source: " + esc(e.sourceName || e.source) + (e.alsoOn && e.alsoOn.length ? " · Also listed on " + e.alsoOn.length + " other site" + (e.alsoOn.length === 1 ? "" : "s") : "")));
    body.appendChild(el("div", "openapp", "On an iPhone? <a href=\"comoevents://event/" + encodeURIComponent(e.id) + "\">Open in the CoMo Events app</a> for reminders, friends and attendance, or <a href=\"" + INSTALL + "\">get the app</a>."));
    inner.appendChild(body);

    var bar = el("div", "actionbar glass");
    var link = e.ticketUrl || e.url;
    if (link) { var a = el("a", "primary", ic("arrow") + (e.ticketUrl ? "Tickets / Register" : "More info")); a.href = link; a.target = "_blank"; a.rel = "noopener"; a.addEventListener("click", function () { track(e.ticketUrl ? "click/tickets" : "click/more-info"); }); bar.appendChild(a); }
    bar.appendChild(roundBtn("share", "Share", function () { shareEvent(e); }));
    if (window.CoMoExtras && effectiveEnd(e) >= now) bar.appendChild(roundBtn("people", "Who's in? Invite friends", function () { CoMoExtras.invite(e); }));
    bar.appendChild(roundBtn("calendar", "Add to calendar", function () { downloadICS(e); }));
    if (e.phone) { var ph = roundBtn("phone", "Call", function () { location.href = "tel:" + e.phone.replace(/[^\d+]/g, ""); }); bar.appendChild(ph); }
    if (e.lat != null || e.address) bar.appendChild(roundBtn("car", "Directions", function () { track("click/directions"); window.open(directionsURL(e), "_blank", "noopener"); }));
    bar.appendChild(heartBtn(e, "dark glass circle"));
    inner.appendChild(bar);

    d.appendChild(inner);
    d.hidden = false; d.scrollTop = 0;
  }
  /// Going / I'm here / Went with everyone's counts (mirrors attendanceCard in EventDetailView).
  function renderAttendance(att, e) {
    var now = new Date(), started = e._start <= new Date(now.getTime() + 2 * 3600e3), over = effectiveEnd(e) < now;
    var c = window.Cloud ? Cloud.count(e.id) : { going: 0, here: 0, went: 0 }, mine = window.Cloud ? Cloud.status(e.id) : null;
    att.innerHTML = '<div class="counts"><span>' + ic("thumb") + " " + c.going + " going</span>" + (c.here ? '<span class="g">' + ic("here") + " " + c.here + " here now</span>" : "") + (c.went ? "<span>" + ic("check") + " " + c.went + " went</span>" : "") + "</div>";
    var btns = el("div", "btns");
    [["going", "Going", "thumb", !over], ["here", "I'm here", "here", started && !over], ["went", "Went", "check", started]].forEach(function (st) {
      if (!st[3]) return;
      var b = el("button", "glass" + (mine === st[0] ? " on " + st[0] : ""), ic(st[2]) + st[1]); b.type = "button";
      b.onclick = function () {
        if (!window.Cloud || (!Cloud.available && !Cloud.session)) { toast("Going and I'm here need you signed in (Profile tab)."); return; }
        if (mine !== st[0]) track("click/" + st[0]);
        if (window.SmartSearch) SmartSearch.learn(e, mine === st[0] ? -4 : mine ? 0 : 4);
        Cloud.setStatus(e, mine === st[0] ? null : st[0]).then(function (msg) { if (msg) toast(msg); });
        renderAttendance(att, e);
      };
      btns.appendChild(b);
    });
    att.appendChild(btns);
    var here = window.Cloud ? Cloud.friendsHere(e.id) : [];
    if (here.length) att.appendChild(el("small", "", ic("people") + " " + esc(here.map(function (f) { return f.name; }).join(", ")) + (here.length === 1 ? " is" : " are") + " here now"));
    if (!window.Cloud || !Cloud.available) att.appendChild(el("small", "", "Counts sync through iCloud; the web app is waiting for its CloudKit token. The <a href=\"" + INSTALL + "\">iPhone app</a> has it all."));
    else if (!Cloud.loggedIn()) att.appendChild(el("small", "", "Kept in this browser. <a href=\"#\" data-tab-link=\"profile\">Sign in</a> to count for everyone and show friends."));
    var link = att.querySelector("[data-tab-link]"); if (link) link.onclick = function (ev) { ev.preventDefault(); closeDetail(); showTab("profile"); };
  }
  function roundBtn(icon, title, fn) { var b = el("button", "glass circle", ic(icon)); b.type = "button"; b.title = title; b.onclick = fn; return b; }
  function toggleMenu(e, hero) {
    var old = hero.querySelector(".menu"); if (old) { old.remove(); return; }
    var m = el("div", "menu glass");
    var s = el("button", "", ic("share") + "Share"); s.onclick = function () { m.remove(); shareEvent(e); }; m.appendChild(s);
    var c = el("button", "", ic("calendar") + "Add to Calendar"); c.onclick = function () { m.remove(); downloadICS(e); }; m.appendChild(c);
    if (window.CoMoExtras) {
      var st = el("button", "", ic("camera") + "Share to Instagram Story"); st.onclick = function () { m.remove(); CoMoExtras.storyShare(e); }; m.appendChild(st);
      var iv = el("button", "", ic("people") + "Who's in? Invite friends"); iv.onclick = function () { m.remove(); CoMoExtras.invite(e); }; m.appendChild(iv);
    }
    if (e.source === "community" && window.Cloud && Cloud.available) {
      var rp = el("button", "danger", ic("flag") + "Report this post"); rp.onclick = function () {
        m.remove();
        var reason = prompt("Why? (Spam or scam, Wrong or misleading, Inappropriate, Not an event)", "Spam or scam"); if (!reason) return;
        Cloud.report(e, reason).then(function (msg) { toast(msg || "Thanks. A moderator will take a look."); });
      }; m.appendChild(rp);
      if (e.submitterID) { var bl = el("button", "danger", ic("flag") + "Block this poster"); bl.onclick = function () { m.remove(); if (confirm("Block and hide their posts? A report is also sent to the moderator.")) { Cloud.block(e.submitterID); Cloud.report(e, "Blocked by a user"); closeDetail(); mergeEvents(); } }; m.appendChild(bl); }
    } else {
      var r = el("button", "danger", ic("flag") + "Report a problem"); r.onclick = function () { m.remove(); if (window.CoMoExtras) CoMoExtras.report(e); }; m.appendChild(r);
    }
    hero.appendChild(m);
    setTimeout(function () { document.addEventListener("click", function h() { m.remove(); document.removeEventListener("click", h); }); }, 0);
  }
  function closeDetail() {
    $("detail").hidden = true; state.selected = null;
    if (miniMap) { miniMap.remove(); miniMap = null; }
    history.replaceState(null, "", location.pathname + (state.tab !== "map" ? "?tab=" + state.tab : ""));
    renderMarkers();
  }
  function directionsURL(e) {
    if (e.lat != null) return "https://maps.apple.com/?daddr=" + e.lat + "," + e.lng + "&q=" + encodeURIComponent(e.venue || e.title);
    return "https://maps.apple.com/?daddr=" + encodeURIComponent(e.address + ", Columbia, MO");
  }

  // ---------- actions ----------
  function toggleFav(e) {
    var learn = window.SmartSearch ? SmartSearch.learn : function () {};
    if (state.favorites.has(e.id)) { state.favorites.delete(e.id); learn(e, -3); } else { state.favorites.add(e.id); learn(e, 3); playSound("favorite"); track("click/save"); }
    store.save("favorites", Array.from(state.favorites));
    syncFriendProfile(); syncAccount();
    renderUpcoming(); renderSaved(); renderMapOverlays();
    if (!$("detail").hidden && state.selected === e.id) { var bar = $("detail").querySelector(".actionbar .heart"); if (bar) { var nb = heartBtn(e, "dark glass circle"); bar.replaceWith(nb); } }
    if (!$("sheet").hidden) { var h = state.hotspots.find(function (x) { return x.events.some(function (y) { return y.id === e.id; }); }); if (h) openSheet(h); }
  }
  function syncFriendProfile() {
    if (!window.Cloud) return;
    Cloud.profileForFriends = { name: state.profile.name || "", favorites: Array.from(state.favorites) };
    if (Cloud.friends.enabled) Cloud.publishFriend();
  }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function icsDate(d) { return d.getUTCFullYear() + pad(d.getUTCMonth() + 1) + pad(d.getUTCDate()) + "T" + pad(d.getUTCHours()) + pad(d.getUTCMinutes()) + "00Z"; }
  function icsText(s) { return String(s || "").replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/[,;]/g, function (c) { return "\\" + c; }); }
  function downloadICS(e) {
    track("click/calendar");
    var end = effectiveEnd(e);
    var lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CoMo Events//Web//EN", "BEGIN:VEVENT",
      "UID:" + e.id + "@comoevents", "DTSTAMP:" + icsDate(new Date()),
      e.allDay ? "DTSTART;VALUE=DATE:" + e._start.getFullYear() + pad(e._start.getMonth() + 1) + pad(e._start.getDate()) : "DTSTART:" + icsDate(e._start),
      e.allDay ? "" : "DTEND:" + icsDate(end),
      "SUMMARY:" + icsText(e.title), "LOCATION:" + icsText([e.venue, e.address].filter(Boolean).join(", ")),
      "DESCRIPTION:" + icsText((e.description ? e.description + "\n\n" : "") + (e.url || "")), e.url ? "URL:" + e.url : "",
      "END:VEVENT", "END:VCALENDAR"].filter(Boolean);
    var blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
    var a = el("a"); a.href = URL.createObjectURL(blob); a.download = (e.title || "event").replace(/[^\w\- ]+/g, "").slice(0, 60) + ".ics"; document.body.appendChild(a); a.click(); a.remove();
    toast("Calendar file downloaded");
  }
  function shareEvent(e) {
    track("click/share");
    var url = location.origin + location.pathname + "?e=" + encodeURIComponent(e.id);
    var text = e.title + " · " + whenText(e) + (e.venue ? " · " + e.venue : "") + "\nFound on CoMo Events, free for iPhone: " + siteRoot() + "get/?c=share";
    if (navigator.share) navigator.share({ title: e.title, text: text, url: url }).catch(function () {});
    else if (navigator.clipboard) navigator.clipboard.writeText(text + "\n" + url).then(function () { toast("Link copied"); });
  }
  var toastTimer;
  function toast(msg) { var t = $("toast"); t.textContent = msg; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 2600); }

  // ---------- tabs ----------
  function showTab(tab) {
    state.tab = tab;
    ["map", "upcoming", "places", "saved", "friends", "profile"].forEach(function (t) { $("screen-" + t).hidden = t !== tab; });
    // Friends lives under Saved now (Places took its spot in the tab bar)
    document.querySelectorAll("#tabbar button").forEach(function (b) { b.classList.toggle("on", b.dataset.tab === (tab === "friends" ? "saved" : tab)); });
    if (tab === "map" && map) setTimeout(function () { map.resize(); }, 50);
    if (tab === "upcoming") renderUpcoming();
    if (tab === "saved") renderSaved();
    if (tab === "profile") renderProfile();
    if (tab === "friends") renderFriends();
    if (tab === "places" && window.CoMoExtras) CoMoExtras.renderPlaces();
    if ($("detail").hidden) history.replaceState(null, "", location.pathname + (tab !== "map" ? "?tab=" + tab : ""));
  }

  // ---------- recompute everything that depends on the filters ----------
  function recompute() {
    var nowR = new Date();
    state.visible = state.override ? state.override.events.filter(function (e) { return effectiveEnd(e) >= nowR; }) : query();
    renderMapOverlays(); renderMarkers();
    if (state.tab === "upcoming") renderUpcoming();
    if (state.tab === "saved") renderSaved();
  }

  /// Feed events plus approved community posts, like EventStore.recombine().
  function mergeEvents(rerender) {
    var ids = new Set((state.feed || []).map(function (e) { return e.id; }));
    var extra = (window.Cloud ? Cloud.community.approved : []).filter(function (e) { return !ids.has(e.id); }).map(function (e) { e._start = parseDate(e.start) || new Date(0); e._end = parseDate(e.end); return e; });
    (state.feed || []).forEach(function (e) {
      ["title", "venue", "address", "price", "organizer"].forEach(function (k) { if (typeof e[k] === "string") e[k] = plain(e[k]) || (k === "title" ? e[k] : null); });
    });
    state.events = (state.feed || []).concat(extra).sort(function (a, b) { return a._start - b._start; });
    if (window.SmartSearch) SmartSearch.setVocab(state.events);
    if (rerender !== false) { recompute(); renderSaved(); }
  }

  // Hooks for extras.js (Places, Who's in?, problem reports, story cards, game day)
  window.CoMo = { state: state, query: query, openDetail: openDetail, closeDetail: closeDetail, toast: toast, showTab: showTab,
    esc: esc, el: el, ic: ic, whenText: whenText, timeText: timeText, kind: kind, kinds: kinds, CATS: CATS, isLive: isLive,
    effectiveEnd: effectiveEnd, startOfDay: startOfDay, inWindow: inWindow, siteRoot: siteRoot, track: track,
    directionsURL: directionsURL, bigCard: bigCard, miniCard: miniCard, recompute: recompute, fmtTime: fmtTime, fmtDay: fmtDay,
    isFreeFood: isFreeFood, isDog: isDog, store: store, renderControls: renderControls,
    getMap: function () { return map; }, openSheet: openSheet, closeSheet: closeSheet, row: row, dayHeader: dayHeader, renderMarkers: renderMarkers,
    priceRange: priceRange, priceBadge: priceBadge, WINDOWS: WINDOWS, AUDIENCES: AUDIENCES, rankWithinDays: rankWithinDays, applyTheme: applyTheme,
    currentTheme: currentTheme, playSound: playSound, heartBtn: heartBtn, matches: matches };

  // ---------- load ----------
  if (window.SmartSearch) {
    SmartSearch.seedInterests(state.profile.interests);
    SmartSearch.fetch("search.json?t=" + Math.floor(Date.now() / 600000)).then(function () { if (state.events.length) recompute(); });
  }
  function load(i) {
    i = i || 0;
    if (i >= FEED.length) { state.error = "Offline; showing the last saved events."; $("count-n").textContent = "Could not load events"; return; }
    fetch(FEED[i] + (FEED[i].indexOf("http") === 0 ? "" : "?t=" + Math.floor(Date.now() / 600000)), { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (feed) {
        state.generatedAt = parseDate(feed.generatedAt); state.error = null;
        state.feed = (feed.events || []).map(function (e) { e._start = parseDate(e.start) || new Date(0); e._end = parseDate(e.end); return e; });
        mergeEvents(false);
        var now = new Date();
        if (!state._windowPicked) { state._windowPicked = true; if (state.events.filter(function (e) { return inWindow(e, "today", now); }).length < 3) state.window = "week"; }
        renderControls(); recompute(); renderSaved();
        state._loadedAt = Date.now();
        // Links like ?e=<id> or a sign-in return are handled on the first load only, not on every refresh.
        if (state._paramsDone) return;
        state._paramsDone = true;
        var params = new URLSearchParams(location.search);
        var want = params.get("e");
        if (want) { var e = state.events.find(function (x) { return x.id === want; }); if (e) openDetail(e); }
        if (params.get("tab") && !want) showTab(params.get("tab"));
        if (params.get("social_error")) toast("Not connected: " + params.get("social_error"));
        if (params.get("login_error")) toast("Not signed in: " + params.get("login_error"));
        if (params.get("login") && window.Cloud) {
          var rid = params.get("login");
          history.replaceState(null, "", location.pathname + "?tab=profile");
          Cloud.finishLogin(rid).then(function (a) {
            var pr = a.profile || {}, p = state.profile;
            if (!p.name && (pr.displayName || a.name)) p.name = pr.displayName || a.name;
            if (!p.avatarUrl && pr.avatarUrl) p.avatarUrl = pr.avatarUrl;
            if (pr.interests && pr.interests.length && !(p.interests || []).length) p.interests = pr.interests;
            (pr.favorites || []).forEach(function (id) { state.favorites.add(id); });
            store.save("profile", p); store.save("favorites", Array.from(state.favorites));
            playSound("signin"); toast("Signed in with " + (a.provider === "facebook" ? "Facebook" : "Google"));
            syncAccount(); showTab("profile"); renderProfile(); renderSaved();
          }).catch(function (e) { toast(e.message); });
        }
        if (params.get("social") && window.Cloud) {
          var sid = params.get("social");
          history.replaceState(null, "", location.pathname + "?tab=friends");
          var finish = function () { Cloud.finishSocial(sid).then(function (msg) { if (msg) toast(msg); renderFriends(); }); };
          if (Cloud.signedIn) finish();
          else Cloud.listeners.push(function (what) { if (what === "auth" && Cloud.signedIn) { var f = finish; finish = function () {}; f(); } });
        }
      })
      .catch(function () { load(i + 1); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-ic]").forEach(function (n) { n.outerHTML = ic(n.dataset.ic); });
    initMap(); addThemeButtons(); renderControls();
    document.querySelectorAll("#tabbar button").forEach(function (b) { b.onclick = function () { showTab(b.dataset.tab); }; });
    $("all-btn").onclick = function () { showTab("upcoming"); };
    $("sheet-close").onclick = closeSheet;
    $("sheet").addEventListener("click", function (ev) { if (ev.target === $("sheet")) closeSheet(); });
    $("refresh-btn").onclick = function () { load(); toast("Refreshing…"); };
    $("post-btn").onclick = openPost;
    $("post-close").onclick = closePost;
    $("post-form").addEventListener("submit", submitPost);
    $("post-photo").addEventListener("change", function (ev) { var f = ev.target.files && ev.target.files[0]; if (f) setPostPhoto(f); ev.target.value = ""; });
    $("post-scan").addEventListener("change", function (ev) { var f = ev.target.files && ev.target.files[0]; if (f) scanFlyer(f); ev.target.value = ""; });
    $("post-form").hasEnd.addEventListener("change", function (ev) { $("post-end").hidden = !ev.target.checked; });
    // Smart fill: a venue name is enough; address, website and the pin come from the venue table or OpenStreetMap.
    var vt; $("post-form").venue.addEventListener("input", function (ev) {
      clearTimeout(vt); var q = ev.target.value.trim(); var hint = $("post-venue-hint");
      if (q.length < 3) { hint.hidden = true; return; }
      vt = setTimeout(function () {
        Cloud.lookupVenue(q).then(function (m) {
          if (!m || $("post-form").venue.value.trim() !== q) return;
          var f = $("post-form");
          if (!f.address.value && m.address) f.address.value = m.address;
          if (!f.link.value && m.website) f.link.value = m.website;
          hint.textContent = "Found " + m.name + (m.address ? " · " + m.address : "") + (m.phone ? " · " + m.phone : "") + (m.fromTable ? "" : " (OpenStreetMap)");
          hint.hidden = false;
        });
      }, 600);
    });
    var waited = 0; (function waitCK() {
      if (window.CloudKit || !window.CK_TOKEN || waited > 8000) { Cloud.setup(); return; }
      waited += 200; setTimeout(waitCK, 200);
    })();
    Cloud.on(function (what) {
      if (what === "community") mergeEvents();
      if (what === "attendance") { renderMapOverlays(); if (state.tab === "upcoming") renderUpcoming(); if (state.tab === "saved") renderSaved(); var a = $("detail").querySelector(".att"); if (a && state.selected) { var ev = state.events.find(function (x) { return x.id === state.selected; }); if (ev) renderAttendance(a, ev); } }
      if (what === "friends") { renderMarkers(); if (state.tab === "friends") renderFriends(); }
      if (what === "auth") { if (wasSignedIn === false && Cloud.signedIn) playSound("signin"); wasSignedIn = !!Cloud.signedIn; }
      if (what === "auth" || what === "ready") { syncFriendProfile(); if (state.tab === "profile") renderProfile(); if (state.tab === "friends") renderFriends(); }
      if (what === "users") { renderMapOverlays(); if (state.tab === "profile") renderProfile(); }
    });
    var t; $("search").addEventListener("input", function (ev) { clearTimeout(t); t = setTimeout(function () { state.search = ev.target.value.trim().toLowerCase(); recompute(); renderUpcoming(); }, 120); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { closeDetail(); closeSheet(); } });
    // Browsers only allow sound after the first tap or click.
    var welcomed = false;
    document.addEventListener("pointerdown", function () { if (!welcomed) { welcomed = true; playSound("welcome"); } }, { once: true });
    load();
    setInterval(function () { recompute(); }, 60000);
    // The feed is rebuilt every hour: check every 20 minutes while the page is open, and right away when a
    // phone brings back a tab that was hidden for 15+ minutes (browsers pause timers in background tabs).
    setInterval(function () { if (!document.hidden) load(); }, 20 * 60000);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && Date.now() - (state._loadedAt || 0) > 15 * 60000) load();
    });
  });
})();
