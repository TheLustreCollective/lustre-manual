# Lustre Operations Manual

The Lustre File System Release 2.x Operations Manual, converted from DocBook XML to a static site built with [Zola](https://www.getzola.org/).

Published at: https://thelustrecollective.github.io/lustre-manual

## Building

Install [Zola](https://www.getzola.org/documentation/getting-started/installation/), then:

```
zola build
```

To run a local development server:

```
zola serve
```

## Converting from DocBook

The `manual/` directory is a git submodule containing the original DocBook 5.0 XML source. After cloning, fetch it with:

```
git submodule init
git submodule update
```

Then regenerate the Markdown content:

```
pip install lxml
python3 tools/convert_docbook.py
```

