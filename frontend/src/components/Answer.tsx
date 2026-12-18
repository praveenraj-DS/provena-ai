import Markdown from 'react-markdown'

/**
 * Renders the assistant's answer: paragraphs, bullet and numbered lists, bold.
 * react-markdown never renders raw HTML, and we drop links, images and
 * headings, so an answer can only ever show plain formatted text.
 */
export function Answer({ text }: { text: string }) {
  return (
    <Markdown
      allowedElements={['p', 'ul', 'ol', 'li', 'strong', 'em', 'br', 'code']}
      unwrapDisallowed
      components={{
        p: ({ children }) => <p className="leading-relaxed [&:not(:first-child)]:mt-2">{children}</p>,
        ul: ({ children }) => <ul className="mt-2 list-disc space-y-1 pl-5 marker:text-neutral-400">{children}</ul>,
        ol: ({ children }) => <ol className="mt-2 list-decimal space-y-1 pl-5 marker:text-neutral-400">{children}</ol>,
        li: ({ children }) => <li className="pl-0.5 leading-relaxed">{children}</li>,
        strong: ({ children }) => <strong className="font-semibold text-neutral-900">{children}</strong>,
        code: ({ children }) => <code className="rounded bg-neutral-100 px-1 text-[0.85em]">{children}</code>,
      }}
    >
      {text}
    </Markdown>
  )
}
