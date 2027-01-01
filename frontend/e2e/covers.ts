import type { Page } from "@playwright/test";
/** Tests never ask Open Library for pictures. */
export const paintCovers = ({ page }: { page: Page }) => page.route("https://covers.openlibrary.org/**", (r) => r.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="270"><rect width="180" height="270" fill="#1f7a63"/></svg>' }));
