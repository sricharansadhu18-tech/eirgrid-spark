import "./globals.css"

export const metadata = {
  title: "Ireland's electricity today",
  description: "Today's all-island electricity readings from the EirGrid Smart Grid Dashboard.",
}

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}
