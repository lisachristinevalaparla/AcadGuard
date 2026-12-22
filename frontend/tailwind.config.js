/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        primary: {
          50: "#eef2ff",
          100: "#e0e7ff",
          500: "#4f46e5",
          600: "#3730a3",
          700: "#312e81",
          900: "#1e1b4b",
        },
        accent: {
          50: "#f0fdfa",
          100: "#ccfbf1",
          500: "#14b8a6",
          600: "#0d9488",
          700: "#0f766e",
        },
        reg: {
          r16: "#0891b2",
          r19: "#64748b",
          r20: "#d97706",
          r23: "#2563eb",
          r26: "#0d9488",
        },
        surface: {
          canvas: "#f8fafc",
          card: "#ffffff",
          subtle: "#f1f5f9",
          border: "#e2e8f0",
        },
        ink: {
          primary: "#0f172a",
          secondary: "#475569",
          muted: "#64748b",
        },
      },
    },
  },
  plugins: [],
};
