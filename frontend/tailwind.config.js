/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "SFMono-Regular", "Consolas", "Liberation Mono", "monospace"],
      },
      colors: {
        brand: {
          50: "#eef4ff",
          100: "#dbe6ff",
          200: "#bed0ff",
          300: "#94b0ff",
          400: "#6786fb",
          500: "#4661f2",
          600: "#3246e2",
          700: "#2937c0",
          800: "#26309b",
          900: "#242f7c",
        },
      },
      boxShadow: {
        panel: "0 1px 2px rgba(8, 15, 32, 0.06), 0 8px 32px -12px rgba(8, 15, 32, 0.25)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: { "fade-up": "fade-up 160ms ease-out" },
    },
  },
  plugins: [],
};
