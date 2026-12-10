/**
 * Tailwind build for CarFlow (standalone CLI v3.4.17, no Node needed):
 *
 *   tailwindcss -c tailwind.config.js -i static/src/tailwind.css -o static/css/tailwind.css --minify
 *
 * The built file is committed; CI rebuilds it and fails if it is stale.
 */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./*/templates/**/*.html",
    "./static/js/**/*.js",
    "./static/maintenance/**/*.js",
    // Widget classes set in forms and class names chosen in views.
    "./*/forms.py",
    "./*/forms/**/*.py",
    "./*/views.py",
    "./*/views/**/*.py",
    "./*/views_*.py",
    "./*/templatetags/**/*.py",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", '"Segoe UI"', "Tahoma", "Arial", "sans-serif"],
      },
      colors: {
        // Desktop layout
        sidebar: "#1e293b",
        main: "#f1f5f9",
        // Maintenance mobile app
        brand: { DEFAULT: "#2563eb", 600: "#1d4ed8", 700: "#1e40af" },
        success: "#16a34a",
        warning: "#d97706",
        danger: "#dc2626",
        muted: "#6b7280",
      },
    },
  },
  plugins: [require("@tailwindcss/forms"), require("@tailwindcss/container-queries")],
};
