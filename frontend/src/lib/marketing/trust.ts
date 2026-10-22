import type { Locale } from "@/lib/i18n-config";
import { AI_DATA_SENT, AI_PROCESSORS } from "@/lib/ai-disclosure";

type Processor = { name: string; location: string; use: string };
/** Same length as T, so a translation cannot silently miss an item. */
type SameLength<T extends readonly unknown[], V> = { [K in keyof T]: V };

export interface TrustCopy {
  meta: { title: string; description: string };
  eyebrow: string;
  title: string;
  subtitle: string;
  onThisPage: string;
  sections: {
    ai: { title: string; does: string; doesItems: string[]; doesNot: string; doesNotItems: string[] };
    processors: { title: string; intro: string; provider: string; location: string; use: string; sentTitle: string; outro: string };
    controls: { title: string; items: { title: string; body: string }[] };
    commitments: { title: string; items: string[] };
    security: { title: string; items: string[] };
    contact: { title: string; body: string; privacy: string; terms: string; cookies: string };
  };
  processors: readonly Processor[];
  dataSent: readonly string[];
}

const viDataSent: SameLength<typeof AI_DATA_SENT, string> = [
  "nội dung CV và tệp CV bạn yêu cầu chúng tôi đọc",
  "mô tả công việc và link tin tuyển dụng",
  "câu trả lời của bạn trong phỏng vấn thử và bài luyện tập",
  "tin nhắn bạn gửi cho người phỏng vấn AI",
  "nội dung hồ sơ LinkedIn, thông tin offer và nội dung tin nhắn chủ động liên hệ (outreach) bạn nhập",
];

const viProcessors: SameLength<typeof AI_PROCESSORS, Processor> = [
  {
    name: "DeepSeek",
    location: "Cộng hòa Nhân dân Trung Hoa",
    use: "tạo nhận xét, bản viết lại, điểm số và câu trả lời trò chuyện bằng AI",
  },
  {
    name: "OpenAI",
    location: "Hoa Kỳ",
    use: "tạo vector văn bản để ghép CV của bạn với các gợi ý",
  },
];

const en: TrustCopy = {
  meta: {
    title: "Trust Center: how Pathwise uses AI and protects your data",
    description: "What AI does at Pathwise Prep, which providers process your data, what is sent, and the controls you have.",
  },
  eyebrow: "Trust Center",
  title: "How Pathwise uses AI and protects your data",
  subtitle: "Plain answers about what AI does, what data it sees and the controls you have.",
  onThisPage: "On this page",
  sections: {
    ai: {
      title: "What AI does here",
      does: "AI helps you",
      doesItems: [
        "score your resume and rewrite weak bullets",
        "run mock interviews and give feedback on your answers",
        "fill in job details and draft outreach messages",
        "suggest experiences and projects for your target roles",
      ],
      doesNot: "AI does not",
      doesNotItems: ["make hiring decisions or contact employers for you", "see your payment details or passwords"],
    },
    processors: {
      title: "Who processes your data",
      intro: "When you use an AI feature, the text you submit is sent to these providers:",
      provider: "Provider",
      location: "Location",
      use: "What it does",
      sentTitle: "What is sent",
      outro: "Only what you submit to an AI feature is sent. We do not send payment data or account credentials.",
    },
    controls: {
      title: "Your controls",
      items: [
        { title: "AI consent", body: "AI features run only after you agree to AI processing. You can withdraw that consent any time in Settings." },
        { title: "Cookie choices", body: "Analytics cookies are off unless you allow them, and you can change your choice any time." },
        { title: "Delete your account", body: "Deleting your account removes your account data and stored files." },
      ],
    },
    commitments: {
      title: "Our commitments",
      items: [
        "We do not use your content to train our own models.",
        "Interview questions and solutions are organized and written in our own words.",
        "Spotted a mistake? Send feedback from any page and we will look into it.",
      ],
    },
    security: {
      title: "Security and service providers",
      items: [
        "Sign-in is handled by Clerk.",
        "Data is stored with Supabase (database) and Cloudflare R2 (files).",
        "The service is hosted on Vercel and Microsoft Azure.",
        "Payments are processed by Stripe, PayOS and SePay. We never store card numbers.",
        "Error reports go to Sentry with request bodies, cookies, credentials and email addresses removed.",
        "Some providers are outside your country, including the United States and China. We ask for your consent to this when you sign up.",
      ],
    },
    contact: {
      title: "Questions",
      body: "Write to us about privacy or data at",
      privacy: "Privacy Policy",
      terms: "Terms of Service",
      cookies: "Cookie settings",
    },
  },
  processors: AI_PROCESSORS,
  dataSent: AI_DATA_SENT,
};

const vi: TrustCopy = {
  meta: {
    title: "Trung tâm tin cậy: cách Pathwise dùng AI và bảo vệ dữ liệu",
    description: "AI làm gì ở Pathwise Prep, nhà cung cấp nào xử lý dữ liệu, dữ liệu nào được gửi và bạn có những quyền kiểm soát nào.",
  },
  eyebrow: "Trung tâm tin cậy",
  title: "Cách Pathwise dùng AI và bảo vệ dữ liệu của bạn",
  subtitle: "Câu trả lời rõ ràng về việc AI làm gì, thấy dữ liệu nào và bạn kiểm soát được gì.",
  onThisPage: "Trong trang này",
  sections: {
    ai: {
      title: "AI làm gì ở đây",
      does: "AI giúp bạn",
      doesItems: [
        "chấm điểm CV và viết lại gạch đầu dòng yếu",
        "phỏng vấn thử và nhận xét câu trả lời",
        "điền thông tin công việc và soạn tin nhắn liên hệ",
        "gợi ý kinh nghiệm và dự án cho vị trí bạn nhắm tới",
      ],
      doesNot: "AI không",
      doesNotItems: ["đưa ra quyết định tuyển dụng hay liên hệ nhà tuyển dụng thay bạn", "thấy thông tin thanh toán hay mật khẩu của bạn"],
    },
    processors: {
      title: "Ai xử lý dữ liệu của bạn",
      intro: "Khi bạn dùng một tính năng AI, nội dung bạn gửi được chuyển tới các nhà cung cấp sau:",
      provider: "Nhà cung cấp",
      location: "Vị trí",
      use: "Vai trò",
      sentTitle: "Dữ liệu được gửi",
      outro: "Chỉ phần bạn gửi cho tính năng AI được chuyển đi. Chúng tôi không gửi thông tin thanh toán hay thông tin đăng nhập.",
    },
    controls: {
      title: "Quyền kiểm soát của bạn",
      items: [
        { title: "Đồng ý dùng AI", body: "Tính năng AI chỉ chạy sau khi bạn đồng ý xử lý bằng AI. Bạn có thể rút lại bất cứ lúc nào trong Cài đặt." },
        { title: "Lựa chọn cookie", body: "Cookie phân tích chỉ bật khi bạn cho phép, và bạn có thể đổi lựa chọn bất cứ lúc nào." },
        { title: "Xóa tài khoản", body: "Xóa tài khoản sẽ xóa dữ liệu tài khoản và các tệp đã lưu." },
      ],
    },
    commitments: {
      title: "Cam kết của chúng tôi",
      items: [
        "Chúng tôi không dùng nội dung của bạn để huấn luyện mô hình của mình.",
        "Câu hỏi phỏng vấn và lời giải được sắp xếp và viết bằng lời của chúng tôi.",
        "Thấy sai sót? Gửi góp ý từ bất kỳ trang nào và chúng tôi sẽ xem xét.",
      ],
    },
    security: {
      title: "Bảo mật và nhà cung cấp dịch vụ",
      items: [
        "Đăng nhập do Clerk xử lý.",
        "Dữ liệu được lưu trên Supabase (cơ sở dữ liệu) và Cloudflare R2 (tệp).",
        "Dịch vụ chạy trên Vercel và Microsoft Azure.",
        "Thanh toán do Stripe, PayOS và SePay xử lý. Chúng tôi không lưu số thẻ.",
        "Báo lỗi gửi tới Sentry sau khi đã bỏ nội dung yêu cầu, cookie, thông tin đăng nhập và địa chỉ email.",
        "Một số nhà cung cấp ở ngoài quốc gia của bạn, gồm Hoa Kỳ và Trung Quốc. Chúng tôi xin bạn đồng ý điều này khi đăng ký.",
      ],
    },
    contact: {
      title: "Câu hỏi",
      body: "Gửi câu hỏi về quyền riêng tư hoặc dữ liệu tới",
      privacy: "Chính sách quyền riêng tư",
      terms: "Điều khoản dịch vụ",
      cookies: "Cài đặt cookie",
    },
  },
  processors: viProcessors,
  dataSent: viDataSent,
};

export const TRUST_COPY: Record<Locale, TrustCopy> = { en, vi };
