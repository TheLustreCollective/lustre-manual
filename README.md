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

## License

This work is licensed under a [Creative Commons Attribution-ShareAlike 3.0 United States License](https://creativecommons.org/licenses/by-sa/3.0/us/).

Copyright 2010, 2011 Oracle and/or its affiliates.
Copyright 2011, 2017 Intel Corporation.
