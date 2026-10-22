/** Page shells (header and document title) for app routes whose body components live in other surfaces. */
export const PAGES_EN = {
  "pages.billing.meta": "Billing",
  "pages.billing.title": "Billing & Credits",
  "pages.billing.subtitle": "Manage your plan and purchase credits",
  "pages.offers.meta": "Offers",
  "pages.offers.title": "Offers & Negotiation",
  "pages.offers.subtitle": "Compare offers side by side and get an AI negotiation plan",
  "pages.onboarding.meta": "Get started",
  "pages.review.meta": "Review queue",
  "pages.review.title": "Review queue",
  "pages.review.subtitle": "Help moderators check pending answers and interview reports",
} as const;

export const PAGES_VI: Record<keyof typeof PAGES_EN, string> = {
  "pages.billing.meta": "Thanh toán",
  "pages.billing.title": "Thanh toán & lượt dùng",
  "pages.billing.subtitle": "Quản lý gói của bạn và mua thêm lượt dùng",
  "pages.offers.meta": "Offer",
  "pages.offers.title": "Offer & đàm phán",
  "pages.offers.subtitle": "So sánh các offer song song và nhận kế hoạch đàm phán từ AI",
  "pages.onboarding.meta": "Bắt đầu",
  "pages.review.meta": "Hàng chờ duyệt",
  "pages.review.title": "Hàng chờ duyệt",
  "pages.review.subtitle": "Giúp người kiểm duyệt xem xét các câu trả lời và bài chia sẻ phỏng vấn đang chờ",
};
