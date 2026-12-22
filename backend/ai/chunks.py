"""Cut a story into pieces that are small enough for the model."""
import html
import re

SIZE = 2000  # characters, about 500 tokens


def paragraphs(content):
    """The plain text of a story (HTML), one item for each paragraph."""
    lines = re.sub(r"</(p|h[1-6]|li|blockquote|pre)>|<br\s*/?>", "\n", content)
    text = html.unescape(re.sub(r"<[^>]*>", "", lines))
    return [" ".join(line.split()) for line in text.split("\n") if line.strip()]


def cut(paragraph, size):
    """Cut a very long paragraph, at a space if there is one."""
    while len(paragraph) > size:
        space = paragraph.rfind(" ", 0, size + 1)
        end = space if space > 0 else size
        yield paragraph[:end]
        paragraph = paragraph[end:].lstrip()
    yield paragraph


def split_text(content, size=SIZE):
    """Join short paragraphs together, so we send as few requests as possible."""
    chunks = []
    for paragraph in paragraphs(content):
        for piece in cut(paragraph, size):
            if chunks and len(chunks[-1]) + len(piece) + 1 <= size:
                chunks[-1] += "\n" + piece
            else:
                chunks.append(piece)
    return chunks
