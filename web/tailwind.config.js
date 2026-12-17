export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ['"Inter Tight"', "system-ui", "sans-serif"] },
      colors: {
        canvas: "#0E0E0E", tile: "#151515", glass: "#1D1D1D",
        ink2: "#8C8C8C", ink3: "#6E6E6E", blue: "#2F6BFF", violet: "#5A4CF5",
      },
    },
  },
};
