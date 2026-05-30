# Regex Corpus

Wikilinks: [[Foo]], [[Foo#bar]], [[Foo|Display]], [[Foo#bar|Display]].

Embeds: ![[image.png]], ![[Foo#sec]].

Markdown link: [text](other.md), [text](other.md#heading), [url](https://example.com),
[ext](../outside.md), [file](file:///etc/hosts).

Tags: #alpha #beta/sub #gamma-one.

Latex inline: $a^2 + b^2 = c^2$. Bad: $ leading $.

Latex block:

$$
x = y
$$

Mermaid:

```mermaid
flowchart TD
   A --> B
```

Not a tag inside code:

```
#nope [[notwiki]]
```
