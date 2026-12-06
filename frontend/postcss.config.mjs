import postcss from "postcss"
import tailwind from "tailwindcss"

export default async (fileContent: string) => {
  const result = await postcss([tailwind()]).process(fileContent, { from: undefined })
  return result.css
}