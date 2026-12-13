/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: { 950: "#070d1a", 900: "#0b1426", 800: "#111d35", 700: "#1a2a4a" },
      },
      fontFamily: { mono: ["Consolas", "ui-monospace", "monospace"] },
    },
  },
  plugins: [],
};
