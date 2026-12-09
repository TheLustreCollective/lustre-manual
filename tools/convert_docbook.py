#!/usr/bin/env python3
"""Convert DocBook 5.0 XML manual to Zola-compatible Markdown."""

import os
import re
import unicodedata
import sys
from pathlib import Path
from lxml import etree

NS = {'db': 'http://docbook.org/ns/docbook',
      'xi': 'http://www.w3.org/2001/XInclude',
      'xl': 'http://www.w3.org/1999/xlink'}

MANUAL_DIR = Path(__file__).resolve().parent.parent / 'manual'
CONTENT_DIR = Path(__file__).resolve().parent.parent / 'content'

# Book structure: (part_dir, part_file, part_title, [chapter_files])
BOOK_STRUCTURE = [
    ('preface', None, 'Preface', ['Preface.xml']),
    ('01-introduction', 'I_LustreIntro.xml',
     'Part I: Introducing the Lustre File System', [
         'UnderstandingLustre.xml',
         'UnderstandingLustreNetworking.xml',
         'UnderstandingFailover.xml',
     ]),
    ('02-installation', 'II_LustreInstallConfig.xml',
     'Part II: Installing and Configuring Lustre', [
         'InstallOverview.xml',
         'SettingUpLustreSystem.xml',
         'ConfiguringStorage.xml',
         'SettingUpBonding.xml',
         'InstallingLustre.xml',
         'ConfiguringLNet.xml',
         'ConfiguringLustre.xml',
         'ConfiguringFailover.xml',
     ]),
    ('03-administration', 'III_LustreAdministration.xml',
     'Part III: Administering Lustre', [
         'LustreMonitoring.xml',
         'LustreOperations.xml',
         'LustreMaintenance.xml',
         'ManagingLNet.xml',
         'LNetMultiRail.xml',
         'UpgradingLustre.xml',
         'BackupAndRestore.xml',
         'ManagingStripingFreeSpace.xml',
         'DataOnMDT.xml',
         'LazySizeOnMDT.xml',
         'FileLevelRedundancy.xml',
         'ManagingFileSystemIO.xml',
         'ManagingFailover.xml',
         'ConfiguringQuotas.xml',
         'LustreHSM.xml',
         'PersistentClientCache.xml',
         'LustreNodemap.xml',
         'LustreSharedSecretKey.xml',
         'ManagingSecurity.xml',
         'ZFSSnapshots.xml',
     ]),
    ('04-tuning', 'IV_LustreTuning.xml',
     'Part IV: Tuning a Lustre File System for Performance', [
         'LNetSelfTest.xml',
         'BenchmarkingTests.xml',
         'LustreTuning.xml',
     ]),
    ('05-troubleshooting', 'V_LustreTroubleshooting.xml',
     'Part V: Troubleshooting a Lustre File System', [
         'LustreTroubleshooting.xml',
         'TroubleShootingRecovery.xml',
         'LustreDebugging.xml',
     ]),
    ('06-reference', 'VI_Reference.xml',
     'Part VI: Reference', [
         'LustreRecovery.xml',
         'LustreProc.xml',
         'UserUtilities.xml',
         'LustreProgrammingInterfaces.xml',
         'SettingLustreProperties.xml',
         'ConfigurationFilesModuleParameters.xml',
         'SystemConfigurationUtilities.xml',
         'LNetConfigurationApi.xml',
     ]),
    ('glossary', None, 'Glossary', ['Glossary.xml']),
]


def sanitize_id(xml_id):
    """Sanitize an xml:id for use as an HTML/Zola anchor.

    Replaces dots with dashes since dots break Zola's heading ID system.
    """
    return xml_id.replace('.', '-')


def slugify(name):
    """Convert CamelCase XML filename to kebab-case slug."""
    name = name.replace('.xml', '')
    # Insert hyphens before uppercase letters
    s = re.sub(r'([a-z])([A-Z])', r'\1-\2', name)
    s = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1-\2', s)
    return s.lower()


def local_name(elem):
    """Get the local name of an element, or None for PIs/comments."""
    if not isinstance(elem.tag, str):
        return None
    return etree.QName(elem.tag).localname


def iter_elements(parent):
    """Iterate over child elements, skipping PIs and comments."""
    for child in parent:
        if not isinstance(child.tag, str):
            continue
        yield child


def build_chapter_path_map():
    """Build a mapping from XML filename to Zola content path."""
    path_map = {}
    for part_dir, _, _, chapters in BOOK_STRUCTURE:
        for ch_file in chapters:
            slug = slugify(ch_file)
            if part_dir in ('preface', 'glossary'):
                path_map[ch_file] = f'{part_dir}/_index.md'
            else:
                path_map[ch_file] = f'{part_dir}/{slug}.md'
    return path_map


def build_xref_map():
    """Scan all XML files for xml:id attributes and build cross-reference map.

    Returns dict mapping xml:id -> (zola_path, title_text)
    """
    xref_map = {}
    chapter_path_map = build_chapter_path_map()

    for part_dir, _, _, chapters in BOOK_STRUCTURE:
        for ch_file in chapters:
            xml_path = MANUAL_DIR / ch_file
            if not xml_path.exists():
                print(f"WARNING: {xml_path} not found", file=sys.stderr)
                continue

            tree = etree.parse(str(xml_path))
            root = tree.getroot()
            zola_path = chapter_path_map[ch_file]

            # Find all elements with xml:id
            for elem in root.iter():
                if not isinstance(elem.tag, str):
                    continue
                xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id')
                if not xml_id:
                    continue

                # Get the title text for this element
                title_el = elem.find('db:title', NS)
                if title_el is not None:
                    title_text = get_text_content(title_el).strip()
                    # Clean up indexterm text from titles
                    title_text = re.sub(r'\s+', ' ', title_text).strip()
                else:
                    title_text = xml_id

                # Determine anchor
                local = etree.QName(elem.tag).localname
                if local in ('chapter', 'preface', 'glossary'):
                    anchor = ''
                elif local == 'title' and xml_id.endswith('.title'):
                    # Title IDs reference the parent chapter
                    base_id = xml_id.rsplit('.title', 1)[0]
                    # Find the parent mapping
                    if base_id in xref_map:
                        xref_map[xml_id] = xref_map[base_id]
                        continue
                    anchor = ''
                else:
                    anchor = f'#{sanitize_id(xml_id)}'

                xref_map[xml_id] = (f'@/{zola_path}', title_text, anchor)

    # Also scan part files for xml:id attributes (e.g. on <part> or <title>)
    for part_dir, part_file, part_title, _ in BOOK_STRUCTURE:
        if not part_file:
            continue
        xml_path = MANUAL_DIR / part_file
        if not xml_path.exists():
            continue
        tree = etree.parse(str(xml_path))
        root = tree.getroot()
        zola_path = f'{part_dir}/_index.md'
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id')
            if not xml_id or xml_id in xref_map:
                continue
            title_el = elem.find('db:title', NS)
            if title_el is not None:
                title_text = re.sub(r'\s+', ' ', get_text_content(title_el).strip())
            else:
                title_text = part_title
            xref_map[xml_id] = (f'@/{zola_path}', title_text, '')

    return xref_map


def get_text_content(elem):
    """Get all text content from an element, stripping tags."""
    parts = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        if not isinstance(child.tag, str):
            # Skip processing instructions and comments
            if child.tail:
                parts.append(child.tail)
            continue
        local = local_name(child)
        if local == 'indexterm':
            pass  # Skip index terms
        else:
            parts.append(get_text_content(child))
        if child.tail:
            parts.append(child.tail)
    return ''.join(parts)


# A line that ends a Tera component: `{% </note> %}` or `{{ <figure ... /> }}`.
COMPONENT_END_RE = re.compile(r'^\s*(\{%\s*</\w+>\s*%\}|\{\{\s*<\w+\b.*/>\s*\}\})\s*$')


def separate_components(md):
    """Ensure a blank line follows every component.

    Zola renders components to HTML *before* Markdown parsing, and a CommonMark
    HTML block runs until the next blank line, so text directly after a
    component would otherwise be emitted as raw (unrendered) Markdown.
    """
    lines = md.split('\n')
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        if (COMPONENT_END_RE.match(line) and i + 1 < len(lines)
                and lines[i + 1].strip()):
            out.append('')
    return '\n'.join(out)


class DocBookConverter:
    def __init__(self, xref_map):
        self.xref_map = xref_map
        self.section_depth = 0

    def convert_file(self, xml_path):
        """Convert a DocBook XML file to Markdown."""
        return separate_components(self._convert_file(xml_path))

    def _convert_file(self, xml_path):
        tree = etree.parse(str(xml_path))
        root = tree.getroot()
        local = etree.QName(root.tag).localname

        if local == 'chapter':
            return self.convert_chapter(root)
        elif local == 'preface':
            return self.convert_chapter(root)
        elif local == 'glossary':
            return self.convert_glossary(root)
        elif local == 'section':
            # Revision.xml is a section included in the preface
            return self.convert_inline_elements(root)
        else:
            print(f"WARNING: Unknown root element: {local}", file=sys.stderr)
            return self.convert_inline_elements(root)

    def convert_chapter(self, elem):
        """Convert a chapter element to Markdown."""
        self.section_depth = 0
        parts = []

        for child in iter_elements(elem):
            ln = local_name(child)
            if ln == 'title':
                continue
            elif ln == 'info':
                continue
            else:
                result = self.convert_element(child)
                if result:
                    parts.append(result)

        return '\n\n'.join(filter(None, parts))

    def convert_glossary(self, elem):
        """Convert glossary to Markdown definition list format."""
        parts = []
        for child in iter_elements(elem):
            local = local_name(child)
            if local == 'title':
                continue
            elif local == 'glossdiv':
                parts.append(self.convert_glossdiv(child))
        return '\n\n'.join(filter(None, parts))

    def convert_glossdiv(self, elem):
        """Convert a glossary division."""
        parts = []
        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = get_text_content(child).strip()
                parts.append(f'## {title}')
            elif local == 'glossentry':
                parts.append(self.convert_glossentry(child))
        return '\n\n'.join(filter(None, parts))

    def convert_glossentry(self, elem):
        """Convert a glossary entry to a definition list item."""
        xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')
        term = ''
        definition = ''
        for child in elem:
            local = local_name(child)
            if local == 'glossterm':
                term = get_text_content(child).strip()
            elif local == 'glossdef':
                def_parts = []
                for defchild in child:
                    result = self.convert_element(defchild)
                    if result:
                        def_parts.append(result)
                definition = '\n'.join(def_parts)

        anchor = f'<a id="{sanitize_id(xml_id)}"></a>\n' if xml_id else ''
        return f'{anchor}**{term}**\n\n: {definition}'

    def convert_element(self, elem):
        """Convert a DocBook element to Markdown."""
        if elem is None:
            return ''
        if not isinstance(elem.tag, str):
            return ''
        local = etree.QName(elem.tag).localname

        # Emit anchor for any element with xml:id (unless handled by specific converters)
        xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')
        anchor_prefix = ''
        if xml_id and local not in ('section', 'figure', 'table', 'chapter',
                                     'preface', 'glossary', 'title'):
            anchor_prefix = f'<a id="{sanitize_id(xml_id)}"></a>\n'

        method = getattr(self, f'convert_{local}', None)
        if method:
            result = method(elem)
        else:
            result = self.convert_children(elem)

        if anchor_prefix and result:
            return anchor_prefix + result
        return result

    def convert_children(self, elem):
        """Convert all children of an element."""
        parts = []
        if elem.text and elem.text.strip():
            parts.append(elem.text)
        for child in elem:
            if not isinstance(child.tag, str):
                if child.tail and child.tail.strip():
                    parts.append(child.tail)
                continue
            result = self.convert_element(child)
            if result:
                parts.append(result)
            if child.tail and child.tail.strip():
                parts.append(child.tail)
        return '\n\n'.join(filter(None, parts))

    def convert_section(self, elem):
        """Convert a section to Markdown with appropriate heading level."""
        self.section_depth += 1
        heading_level = min(self.section_depth + 1, 6)  # ## for top-level sections
        parts = []

        xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')

        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
                # Collapse XML whitespace/newlines to single spaces
                title = re.sub(r'\s+', ' ', title)
                anchor = f' {{#{sanitize_id(xml_id)}}}' if xml_id else ''
                parts.append(f'{"#" * heading_level} {title}{anchor}')
            else:
                result = self.convert_element(child)
                if result:
                    parts.append(result)

        self.section_depth -= 1
        return '\n\n'.join(filter(None, parts))

    def convert_para(self, elem):
        """Convert a paragraph to Markdown."""
        # Check if paragraph contains block-level elements
        block_tags = ('table', 'informaltable', 'itemizedlist', 'orderedlist',
                      'variablelist', 'screen', 'programlisting', 'figure',
                      'note', 'warning', 'caution', 'important', 'tip',
                      'procedure', 'example', 'blockquote')
        has_block = any(isinstance(c.tag, str) and local_name(c) in block_tags
                        for c in elem)

        if has_block:
            # Use block-aware conversion that handles mixed inline/block content
            return self.convert_para_with_blocks(elem, block_tags)

        text = self.convert_inline_text(elem).strip()
        if not text:
            return ''
        # Collapse XML indentation/line breaks to single spaces
        text = re.sub(r'\s+', ' ', text)
        return text

    def convert_para_with_blocks(self, elem, block_tags):
        """Convert a paragraph containing both inline and block elements."""
        parts = []
        inline_parts = []

        # Collect leading text
        if elem.text:
            inline_parts.append(elem.text)

        for child in elem:
            if not isinstance(child.tag, str):
                if child.tail:
                    inline_parts.append(child.tail)
                continue

            local = local_name(child)

            if local in block_tags:
                # Flush any accumulated inline content
                if inline_parts:
                    inline_text = ''.join(inline_parts)
                    inline_text = re.sub(r'\s+', ' ', inline_text).strip()
                    if inline_text:
                        parts.append(inline_text)
                    inline_parts = []

                # Add the block element
                result = self.convert_element(child)
                if result:
                    parts.append(result)

                # Collect tail text after block element
                if child.tail:
                    inline_parts.append(child.tail)
            else:
                # Inline element - convert and add to inline parts
                result = self.convert_inline_element(child, local)
                inline_parts.append(result)
                if child.tail:
                    inline_parts.append(child.tail)

        # Flush any remaining inline content
        if inline_parts:
            inline_text = ''.join(inline_parts)
            inline_text = re.sub(r'\s+', ' ', inline_text).strip()
            if inline_text:
                parts.append(inline_text)

        return '\n\n'.join(filter(None, parts))

    def convert_simpara(self, elem):
        """Convert a simple paragraph."""
        return self.convert_para(elem)

    def convert_formalpara(self, elem):
        """Convert a formal paragraph (with title)."""
        title = ''
        body = ''
        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
            elif local == 'para':
                body = self.convert_inline_text(child).strip()
        if title:
            return f'**{title}** {body}'
        return body

    def convert_inline_text(self, elem):
        """Convert inline elements within a paragraph."""
        parts = []
        if elem.text:
            parts.append(elem.text)

        for child in elem:
            if not isinstance(child.tag, str):
                # Skip processing instructions and comments
                if child.tail:
                    parts.append(child.tail)
                continue
            local = local_name(child)
            result = self.convert_inline_element(child, local)
            parts.append(result)
            if child.tail:
                tail = child.tail
                # Skip tail text that duplicates xref link title
                if local == 'xref' and result.startswith('['):
                    link_text = result.split('](')[0][1:]
                    tail_stripped = tail.strip()
                    if tail_stripped and tail_stripped in link_text:
                        continue
                # Ensure space after emphasis markers before word characters
                if (result and tail and tail[0].isalnum()
                        and (result.endswith('**') or result.endswith('*'))):
                    tail = ' ' + tail
                parts.append(tail)

        return ''.join(parts)

    def convert_inline_element(self, elem, local):
        """Convert a single inline element."""
        if local == 'emphasis':
            role = elem.get('role', '')
            text = self.convert_inline_text(elem)
            # Normalize whitespace to prevent emphasis markers spanning lines
            text = re.sub(r'\s+', ' ', text).strip()
            if not text:
                return ''
            if role == 'bold':
                # Collapse nested bold(italic) to just bold
                m = re.match(r'^\*([^*]+)\*$', text)
                if m:
                    text = m.group(1).strip()
                return f'**{text}**'
            else:
                # Collapse nested italic(bold) to just bold
                m = re.match(r'^\*\*([^*]+)\*\*$', text)
                if m:
                    return text  # Already bold, don't double-wrap
                return f'*{text}*'

        elif local in ('literal', 'command', 'filename', 'computeroutput',
                       'option', 'package', 'classname', 'methodname',
                       'function', 'parameter', 'envar', 'constant',
                       'systemitem', 'code', 'varname', 'type', 'property'):
            text = self.convert_inline_text(elem)
            if text:
                # Escape backticks inside code spans
                if '`' in text:
                    return f'`` {text} ``'
                return f'`{text}`'
            return ''

        elif local == 'replaceable':
            text = self.convert_inline_text(elem)
            return f'*{text}*'

        elif local == 'userinput':
            text = self.convert_inline_text(elem)
            if '`' in text:
                return f'**`` {text} ``**'
            return f'**`{text}`**'

        elif local == 'prompt':
            return self.convert_inline_text(elem)

        elif local == 'superscript':
            text = self.convert_inline_text(elem)
            return f'<sup>{text}</sup>'

        elif local == 'subscript':
            text = self.convert_inline_text(elem)
            return f'<sub>{text}</sub>'

        elif local == 'xref':
            return self.convert_xref(elem)

        elif local == 'link':
            return self.convert_link(elem)

        elif local == 'anchor':
            xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')
            if xml_id:
                return f'<a id="{sanitize_id(xml_id)}"></a>'
            return ''

        elif local == 'indexterm':
            return ''  # Strip index terms

        elif local == 'footnote':
            return self.convert_footnote(elem)

        elif local == 'citetitle':
            text = self.convert_inline_text(elem)
            return f'*{text}*'

        elif local == 'trademark':
            text = self.convert_inline_text(elem)
            return f'{text}(TM)'

        elif local == 'quote':
            text = self.convert_inline_text(elem)
            return f'"{text}"'

        elif local in ('phrase', 'firstterm', 'glossterm', 'wordasword',
                       'productname', 'application', 'guimenu', 'guimenuitem',
                       'guilabel', 'guibutton', 'keycap', 'keycombo',
                       'accel', 'uri', 'email', 'foreignphrase', 'acronym',
                       'abbrev'):
            return self.convert_inline_text(elem)

        elif local in ('inlinemediaobject', 'mediaobject'):
            return self.convert_mediaobject_inline(elem)

        elif local == 'note':
            return self.convert_note(elem)

        elif local == 'warning':
            return self.convert_warning(elem)

        elif local == 'caution':
            return self.convert_caution(elem)

        elif local == 'important':
            return self.convert_important(elem)

        elif local == 'tip':
            return self.convert_tip(elem)

        elif local == 'itemizedlist':
            return '\n' + self.convert_itemizedlist(elem) + '\n'

        elif local == 'orderedlist':
            return '\n' + self.convert_orderedlist(elem) + '\n'

        elif local == 'screen':
            return '\n' + self.convert_screen(elem) + '\n'

        elif local == 'programlisting':
            return '\n' + self.convert_programlisting(elem) + '\n'

        elif local == 'informaltable':
            return '\n' + self.convert_informaltable(elem) + '\n'

        elif local == 'table':
            return '\n' + self.convert_table(elem) + '\n'

        elif local == 'variablelist':
            return '\n' + self.convert_variablelist(elem) + '\n'

        elif local == 'figure':
            return '\n' + self.convert_figure(elem) + '\n'

        elif local == 'blockquote':
            return '\n' + self.convert_blockquote(elem) + '\n'

        elif local == 'sidebar':
            return self.convert_children(elem)

        else:
            # Default: try to get text content
            return self.convert_inline_text(elem)

    def convert_xref(self, elem):
        """Convert an xref element to a Markdown link."""
        linkend = elem.get('linkend', '')
        if linkend in self.xref_map:
            zola_path, title, anchor = self.xref_map[linkend]
            return f'[{title}]({zola_path}{anchor})'
        else:
            return f'[{linkend}](#{linkend})'

    def convert_link(self, elem):
        """Convert a link element to a Markdown link."""
        href = elem.get('{http://www.w3.org/1999/xlink}href', '')
        linkend = elem.get('linkend', '')
        text = self.convert_inline_text(elem).strip()

        if href:
            if not text:
                text = href
            return f'[{text}]({href})'
        elif linkend:
            endterm = elem.get('endterm', '')
            if not text and linkend in self.xref_map:
                _, title, anchor = self.xref_map[linkend]
                return f'[{title}](@/{self.xref_map[linkend][0].lstrip("@/")}{anchor})'
            elif not text and endterm and endterm in self.xref_map:
                _, title, anchor = self.xref_map[endterm]
                if linkend in self.xref_map:
                    target_path = self.xref_map[linkend][0]
                    target_anchor = self.xref_map[linkend][2]
                    return f'[{title}]({target_path}{target_anchor})'
                return f'[{title}](#{linkend})'
            elif linkend in self.xref_map:
                zola_path, title, anchor = self.xref_map[linkend]
                if not text:
                    text = title
                return f'[{text}]({zola_path}{anchor})'
            else:
                if not text:
                    text = linkend
                return f'[{text}](#{linkend})'
        else:
            return text if text else ''

    def convert_footnote(self, elem):
        """Convert footnote to inline parenthetical."""
        text = self.convert_children(elem).strip()
        return f' ({text})'

    def convert_itemizedlist(self, elem):
        """Convert an itemized list to Markdown bullet list."""
        items = []
        for child in elem:
            local = local_name(child)
            if local == 'listitem':
                item_text = self.convert_listitem(child)
                items.append(f'- {item_text}')
            elif local == 'title':
                title = self.convert_inline_text(child).strip()
                items.append(f'**{title}**\n')
        return '\n'.join(items)

    def convert_orderedlist(self, elem):
        """Convert an ordered list to Markdown numbered list."""
        items = []
        for i, child in enumerate(elem, 1):
            local = local_name(child)
            if local == 'listitem':
                marker = f'{i}. '
                item_text = self.convert_listitem(child, indent=' ' * len(marker))
                items.append(f'{marker}{item_text}')
            elif local == 'title':
                title = self.convert_inline_text(child).strip()
                items.append(f'**{title}**\n')
        return '\n'.join(items)

    def convert_listitem(self, elem, indent='  '):
        """Convert a list item, handling multiple paragraphs.

        Continuation lines are indented to the item's content column
        (the width of its list marker) so they stay inside the item.
        """
        parts = []
        first = True
        for child in elem:
            result = self.convert_element(child)
            if result:
                if first:
                    # For the first child, only the first line is unindented
                    # Subsequent lines (e.g., nested lists) need indentation
                    lines = result.split('\n')
                    if len(lines) > 1:
                        first_line = lines[0]
                        rest_lines = '\n'.join(indent + line if line else ''
                                               for line in lines[1:])
                        parts.append(first_line + '\n' + rest_lines)
                    else:
                        parts.append(result)
                    first = False
                else:
                    # Indent continuation paragraphs
                    indented = '\n'.join(indent + line if line else ''
                                        for line in result.split('\n'))
                    parts.append(indented)
        return '\n'.join(parts)

    def convert_variablelist(self, elem):
        """Convert a variable list to Markdown definition list."""
        items = []
        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
                items.append(f'**{title}**\n')
            elif local == 'varlistentry':
                items.append(self.convert_varlistentry(child))
        return '\n\n'.join(filter(None, items))

    def convert_varlistentry(self, elem):
        """Convert a variable list entry."""
        terms = []
        definitions = []
        for child in elem:
            local = local_name(child)
            if local == 'term':
                terms.append(self.convert_inline_text(child).strip())
            elif local == 'listitem':
                def_parts = []
                for defchild in child:
                    result = self.convert_element(defchild)
                    if result:
                        def_parts.append(result)
                definitions.append('\n\n'.join(def_parts))

        term_text = ', '.join(terms)
        def_text = '\n\n'.join(definitions)
        # Indent definition text for proper definition list rendering
        def_lines = def_text.split('\n')
        indented = '\n'.join(('  ' + line if line.strip() else '') for line in def_lines)
        return f'**{term_text}**\n\n{indented}'

    def convert_screen(self, elem):
        """Convert a screen element to a fenced code block."""
        text = self._get_raw_text(elem)
        # Remove trailing whitespace from each line
        lines = [line.rstrip() for line in text.split('\n')]
        # Remove leading/trailing empty lines
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        content = '\n'.join(lines)
        return f'```console\n{content}\n```'

    def convert_programlisting(self, elem):
        """Convert a programlisting to a fenced code block."""
        lang = elem.get('language', '')
        text = self._get_raw_text(elem)
        lines = [line.rstrip() for line in text.split('\n')]
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        content = '\n'.join(lines)
        return f'```{lang}\n{content}\n```'

    def _get_raw_text(self, elem):
        """Get raw text from a code block element, preserving whitespace."""
        parts = []
        if elem.text:
            parts.append(elem.text)
        for child in elem:
            if not isinstance(child.tag, str):
                if child.tail:
                    parts.append(child.tail)
                continue
            local = local_name(child)
            if local == 'prompt':
                if child.text:
                    parts.append(child.text)
            elif local == 'userinput':
                if child.text:
                    parts.append(child.text)
                for subchild in child:
                    parts.append(self._get_raw_text(subchild))
                    if subchild.tail:
                        parts.append(subchild.tail)
            elif local == 'replaceable':
                if child.text:
                    parts.append(child.text)
            elif local == 'emphasis':
                if child.text:
                    parts.append(child.text)
            elif local == 'computeroutput':
                if child.text:
                    parts.append(child.text)
            elif local == 'literal':
                if child.text:
                    parts.append(child.text)
            elif local == 'co':
                pass  # Skip callout markers
            else:
                parts.append(self._get_raw_text(child))
            if child.tail:
                parts.append(child.tail)
        return ''.join(parts)

    def convert_note(self, elem):
        """Convert a note admonition."""
        return self._convert_admonition(elem, 'note')

    def convert_warning(self, elem):
        """Convert a warning admonition."""
        return self._convert_admonition(elem, 'warning')

    def convert_caution(self, elem):
        """Convert a caution admonition."""
        return self._convert_admonition(elem, 'caution')

    def convert_important(self, elem):
        """Convert an important admonition."""
        return self._convert_admonition(elem, 'important')

    def convert_tip(self, elem):
        """Convert a tip admonition."""
        return self._convert_admonition(elem, 'tip')

    def _convert_admonition(self, elem, kind):
        """Convert an admonition element to a Tera component block."""
        parts = []
        for child in elem:
            local = local_name(child)
            if local == 'title':
                # Include title as bold first line
                title = self.convert_inline_text(child).strip()
                parts.append(f'**{title}**\n')
            else:
                result = self.convert_element(child)
                if result:
                    parts.append(result)

        content = '\n\n'.join(filter(None, parts))
        # Blank lines around the body let Zola parse it as Markdown
        # (see templates/components.html).
        return f'{{% <{kind}> %}}\n\n{content}\n\n{{% </{kind}> %}}'

    def convert_table(self, elem):
        """Convert a formal table to Markdown."""
        xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')
        title = ''
        table_md = ''

        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
            elif local == 'tgroup':
                table_md = self.convert_tgroup(child)

        anchor = f'<a id="{sanitize_id(xml_id)}"></a>\n' if xml_id else ''
        caption = f'\n*{title}*' if title else ''
        return f'{anchor}{table_md}{caption}'

    def convert_informaltable(self, elem):
        """Convert an informal table to Markdown."""
        for child in elem:
            local = local_name(child)
            if local == 'tgroup':
                return self.convert_tgroup(child)
        return ''

    def convert_tgroup(self, tgroup):
        """Convert a tgroup to a Markdown table."""
        cols = int(tgroup.get('cols', '2'))
        header_rows = []
        body_rows = []
        colwidths = []

        for child in tgroup:
            local = local_name(child)
            if local == 'thead':
                for row in child:
                    if local_name(row) == 'row':
                        header_rows.append(self.convert_table_row(row, cols))
            elif local == 'tbody':
                for row in child:
                    if local_name(row) == 'row':
                        body_rows.append(self.convert_table_row(row, cols))
            elif local == 'colspec':
                cw = child.get('colwidth', '')
                if cw:
                    colwidths.append(cw)

        lines = []
        if header_rows:
            lines.append('| ' + ' | '.join(header_rows[0]) + ' |')
            lines.append('| ' + ' | '.join(['---'] * len(header_rows[0])) + ' |')
        else:
            # No header - create empty header
            lines.append('| ' + ' | '.join([''] * cols) + ' |')
            lines.append('| ' + ' | '.join(['---'] * cols) + ' |')

        for row in body_rows:
            lines.append('| ' + ' | '.join(row) + ' |')

        table_md = '\n'.join(lines)

        # Wrap in table component if colwidths are present
        widths_str = self._colwidths_to_percentages(colwidths)
        if widths_str:
            return f'{{% <table widths="{widths_str}"> %}}\n\n{table_md}\n\n{{% </table> %}}'

        return table_md

    @staticmethod
    def _colwidths_to_percentages(colwidths):
        """Convert DocBook star-notation colwidths to comma-separated percentages.

        E.g. ['3*', '10*'] -> '23,77'
        Returns empty string if no valid widths found.
        """
        if not colwidths:
            return ''
        values = []
        for cw in colwidths:
            # Strip the trailing '*' and parse as float
            cw = cw.strip().rstrip('*')
            try:
                values.append(float(cw))
            except ValueError:
                return ''
        total = sum(values)
        if total <= 0:
            return ''
        percentages = [round(v / total * 100) for v in values]
        return ','.join(str(p) for p in percentages)

    def convert_table_row(self, row, expected_cols):
        """Convert a table row to a list of cell texts."""
        cells = []
        for child in row:
            local = local_name(child)
            if local == 'entry':
                cell_text = self.convert_table_entry(child)
                # Replace pipes in cell content to avoid breaking table
                cell_text = cell_text.replace('|', '\\|')
                cells.append(cell_text)
        # Pad with empty cells if needed
        while len(cells) < expected_cols:
            cells.append('')
        return cells

    def convert_table_entry(self, entry):
        """Convert a table entry/cell to inline text."""
        # Check if entry has block-level children (para, lists, etc.)
        block_tags = ('para', 'simpara', 'itemizedlist', 'orderedlist',
                      'screen', 'programlisting', 'note', 'warning')
        has_block = any(isinstance(c.tag, str) and local_name(c) in block_tags
                        for c in entry)
        if not has_block:
            # Entry has inline/text content only (no block wrappers)
            text = self.convert_inline_text(entry).strip()
            # Collapse whitespace for table cells
            text = re.sub(r'\s+', ' ', text).strip()
            return text.replace('|', '\\|')

        parts = []
        for child in entry:
            if not isinstance(child.tag, str):
                if child.tail and child.tail.strip():
                    parts.append(child.tail.strip())
                continue
            local = local_name(child)
            if local == 'para':
                text = self.convert_inline_text(child).strip()
                if text:
                    parts.append(text)
            elif local == 'simpara':
                text = self.convert_inline_text(child).strip()
                if text:
                    parts.append(text)
            elif local in ('itemizedlist', 'orderedlist'):
                # Flatten lists in table cells
                for li in child:
                    if local_name(li) == 'listitem':
                        text = self.convert_listitem(li).strip()
                        if text:
                            parts.append(text)
            elif local == 'screen':
                text = self._get_raw_text(child).strip()
                if text:
                    if '`' in text:
                        parts.append(f'`` {text} ``')
                    else:
                        parts.append(f'`{text}`')
            elif local == 'programlisting':
                text = self._get_raw_text(child).strip()
                if text:
                    if '`' in text:
                        parts.append(f'`` {text} ``')
                    else:
                        parts.append(f'`{text}`')
            elif local == 'note':
                text = self.convert_children(child).strip()
                parts.append(f'Note: {text}')
            elif local == 'warning':
                text = self.convert_children(child).strip()
                parts.append(f'Warning: {text}')
            else:
                text = self.convert_inline_text(child).strip()
                if text:
                    parts.append(text)

        # Normalize table cell content (must be single-line for markdown tables)
        cleaned = []
        for p in parts:
            # Replace admonition components with inline text for table cells
            p = re.sub(r'\{%\s*<(\w+)>\s*%\}\s*(.*?)\s*\{%\s*</\1>\s*%\}',
                        lambda m: f'{m.group(1).title()}: {m.group(2).strip()}',
                        p, flags=re.DOTALL)
            # Replace fenced code blocks with inline code
            p = re.sub(r'```\w*\n(.*?)\n```',
                        lambda m: '`' + m.group(1).replace('\n', ' ').strip() + '`',
                        p, flags=re.DOTALL)
            # Collapse whitespace (XML indentation) to single spaces
            p = re.sub(r'\s+', ' ', p).strip()
            cleaned.append(p)
        return ' <br> '.join(cleaned)

    def convert_figure(self, elem):
        """Convert a figure to a Tera component."""
        xml_id = elem.get('{http://www.w3.org/XML/1998/namespace}id', '')
        title = ''
        src = ''

        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = get_text_content(child).strip()
            elif local == 'mediaobject':
                src = self._get_image_src(child)

        if src:
            # Normalize the path
            src = re.sub(r'^\.?/?figures/', '/figures/', src)
            anchor = f'<a id="{sanitize_id(xml_id)}"></a>\n' if xml_id else ''
            alt = title or ''
            return f'{anchor}{{{{ <figure src="{src}" caption="{title}" alt="{alt}" /> }}}}'
        return ''

    def convert_mediaobject(self, elem):
        """Convert a standalone mediaobject."""
        src = self._get_image_src(elem)
        if src:
            src = re.sub(r'^\.?/?figures/', '/figures/', src)
            return f'{{{{ <figure src="{src}" /> }}}}'
        return ''

    def convert_mediaobject_inline(self, elem):
        """Convert an inline mediaobject."""
        src = self._get_image_src(elem)
        if src:
            src = re.sub(r'^\.?/?figures/', '/figures/', src)
            return f'![](/figures/{os.path.basename(src)})'
        return ''

    def _get_image_src(self, mediaobject):
        """Extract image source from a mediaobject."""
        for child in mediaobject:
            local = local_name(child)
            if local == 'imageobject':
                for img in child:
                    if local_name(img) == 'imagedata':
                        return img.get('fileref', '')
        return ''

    def convert_blockquote(self, elem):
        """Convert a blockquote."""
        parts = []
        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
                parts.append(f'**{title}**')
            else:
                result = self.convert_element(child)
                if result:
                    parts.append(result)

        content = '\n\n'.join(filter(None, parts))
        # Prefix each line with >
        lines = content.split('\n')
        quoted = '\n'.join(f'> {line}' for line in lines)
        return quoted

    def convert_partintro(self, elem):
        """Convert a part introduction."""
        return self.convert_children(elem)

    def convert_revhistory(self, elem):
        """Skip revision history."""
        return ''

    def convert_info(self, elem):
        """Skip info elements."""
        return ''

    def convert_indexterm(self, elem):
        """Strip index terms."""
        return ''

    def convert_remark(self, elem):
        """Strip remarks."""
        return ''

    def convert_calloutlist(self, elem):
        """Convert callout list to numbered list."""
        items = []
        for child in elem:
            local = local_name(child)
            if local == 'callout':
                text = self.convert_children(child).strip()
                items.append(f'- {text}')
        return '\n'.join(items)

    def convert_procedure(self, elem):
        """Convert a procedure to a numbered list."""
        items = []
        for i, child in enumerate(elem, 1):
            local = local_name(child)
            if local == 'step':
                text = self.convert_children(child).strip()
                items.append(f'{i}. {text}')
            elif local == 'title':
                title = self.convert_inline_text(child).strip()
                items.append(f'**{title}**\n')
        return '\n'.join(items)

    def convert_step(self, elem):
        """Convert a step element."""
        return self.convert_children(elem)

    def convert_substeps(self, elem):
        """Convert substeps to a nested list."""
        items = []
        for i, child in enumerate(elem, 1):
            local = local_name(child)
            if local == 'step':
                text = self.convert_children(child).strip()
                items.append(f'   {i}. {text}')
        return '\n'.join(items)

    def convert_example(self, elem):
        """Convert an example block."""
        parts = []
        for child in elem:
            local = local_name(child)
            if local == 'title':
                title = self.convert_inline_text(child).strip()
                parts.append(f'**Example: {title}**')
            else:
                result = self.convert_element(child)
                if result:
                    parts.append(result)
        return '\n\n'.join(filter(None, parts))

    def convert_caution(self, elem):
        """Convert caution admonition."""
        return self._convert_admonition(elem, 'caution')

    # Helper for xi:include - these are resolved at parse time if using
    # XInclude processing, but we handle them manually
    def convert_include(self, elem):
        """Handle xi:include - should not normally be reached."""
        return ''


def convert_part_intro(part_file, xref_map):
    """Extract part introduction content from a part XML file."""
    if not part_file:
        return ''

    xml_path = MANUAL_DIR / part_file
    if not xml_path.exists():
        return ''

    tree = etree.parse(str(xml_path))
    root = tree.getroot()

    converter = DocBookConverter(xref_map)
    parts = []

    for child in root:
        local = local_name(child)
        if local == 'partintro':
            result = converter.convert_element(child)
            if result:
                parts.append(result)

    return '\n\n'.join(filter(None, parts))


def get_chapter_title(xml_path):
    """Extract the chapter title from an XML file."""
    tree = etree.parse(str(xml_path))
    root = tree.getroot()
    local = etree.QName(root.tag).localname

    title_elem = root.find('db:title', NS)
    if title_elem is None and local == 'section':
        title_elem = root.find('db:title', NS)

    if title_elem is not None:
        title = get_text_content(title_elem).strip()
        return re.sub(r'\s+', ' ', title)

    return xml_path.stem


CONTENTS_PAGE = 'contents.md'


def _zola_heading_slug(text):
    """Approximate Zola's auto-generated heading id (slug crate)."""
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)   # links -> text
    text = re.sub(r'<[^>]+>', '', text)                      # inline HTML
    text = re.sub(r'[`*]', '', text)
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _page_headings(md_text):
    """Yield (level, text, anchor) for Markdown headings outside code fences."""
    in_fence = False
    seen = set()
    for line in md_text.split('\n'):
        if re.match(r'^\s*(```|~~~)', line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r'^(#{2,6})\s+(.*?)\s*$', line)
        if not m:
            continue
        level, text = len(m.group(1)), m.group(2)
        am = re.search(r'\s*\{#([^}]+)\}$', text)
        if am:
            anchor, text = am.group(1), text[:am.start()]
        else:
            # Zola de-duplicates auto ids within a page by appending -1, -2, ...
            base = anchor = _zola_heading_slug(text)
            n = 0
            while anchor in seen:
                n += 1
                anchor = f'{base}-{n}'
        seen.add(anchor)
        yield level, text.strip(), anchor


def _link_text(text):
    """Heading text usable inside [...] (no nested links)."""
    return re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)


def _page_title(md_path):
    m = re.search(r'^title = "(.*)"$', md_path.read_text(), re.M)
    return m.group(1).replace('\\"', '"') if m else md_path.stem


def write_contents_page():
    """Generate content/contents.md: the full table of contents of the manual."""
    out = ['+++', 'title = "Table of Contents"', 'weight = 98', '+++', '',
           'The complete table of contents of the Lustre Operations Manual, '
           'generated from the chapter headings.', '']

    def add_headings(md_path, rel, base_indent):
        for level, text, anchor in _page_headings(md_path.read_text()):
            indent = base_indent + '  ' * (level - 2)
            out.append(f'{indent}- [{_link_text(text)}](@/{rel}#{anchor})')

    for part_dir, _part_file, _part_title, chapters in BOOK_STRUCTURE:
        index = CONTENT_DIR / part_dir / '_index.md'
        index_rel = f'{part_dir}/_index.md'
        out.append(f'## [{_page_title(index)}](@/{index_rel})')
        out.append('')
        if part_dir == 'preface':
            add_headings(index, index_rel, '')
        elif part_dir != 'glossary':
            for ch_file in chapters:
                md_path = CONTENT_DIR / part_dir / f'{slugify(ch_file)}.md'
                if not md_path.exists():
                    continue
                rel = f'{part_dir}/{md_path.name}'
                out.append(f'- [{_page_title(md_path)}](@/{rel})')
                add_headings(md_path, rel, '  ')
        out.append('')

    (CONTENT_DIR / CONTENTS_PAGE).write_text('\n'.join(out))
    print(f"  Generated {CONTENTS_PAGE}")


def main():
    print("Building cross-reference map...")
    xref_map = build_xref_map()
    print(f"  Found {len(xref_map)} cross-references")

    converter = DocBookConverter(xref_map)

    # Clean output directory, preserving standalone pages
    import shutil
    standalone_pages = {}
    if CONTENT_DIR.exists():
        for f in CONTENT_DIR.glob('*.md'):
            if f.name != '_index.md':
                standalone_pages[f.name] = f.read_text()
        shutil.rmtree(CONTENT_DIR)
    CONTENT_DIR.mkdir(parents=True)
    for name, text in standalone_pages.items():
        (CONTENT_DIR / name).write_text(text)

    # Create root _index.md
    root_index = '''+++
title = "Lustre Operations Manual"
sort_by = "weight"
template = "index.html"
+++

Lustre File System Release 2.x Operations Manual

Copyright 2010, 2011 Oracle and/or its affiliates.
Copyright 2011, 2017 Intel Corporation.
'''
    (CONTENT_DIR / '_index.md').write_text(root_index)

    # Process each part/section
    for weight, (part_dir, part_file, part_title, chapters) in enumerate(BOOK_STRUCTURE, 1):
        part_path = CONTENT_DIR / part_dir
        part_path.mkdir(parents=True, exist_ok=True)

        # Part introduction content
        intro_content = convert_part_intro(part_file, xref_map)

        # Special handling for preface and glossary (content goes in _index.md)
        if part_dir == 'preface':
            ch_file = chapters[0]
            xml_path = MANUAL_DIR / ch_file
            title = get_chapter_title(xml_path)
            content = converter.convert_file(xml_path)

            index_md = f'''+++
title = "{title}"
weight = {weight}
sort_by = "weight"
+++

{content}
'''
            (part_path / '_index.md').write_text(index_md)
            print(f"  Converted {ch_file} -> {part_dir}/_index.md")
            continue

        elif part_dir == 'glossary':
            ch_file = chapters[0]
            xml_path = MANUAL_DIR / ch_file
            title = get_chapter_title(xml_path)
            content = converter.convert_file(xml_path)

            index_md = f'''+++
title = "{title}"
weight = {weight}
sort_by = "weight"
+++

{content}
'''
            (part_path / '_index.md').write_text(index_md)
            print(f"  Converted {ch_file} -> {part_dir}/_index.md")
            continue

        # Create section _index.md
        desc = ''
        index_md = f'''+++
title = "{part_title}"
weight = {weight}
sort_by = "weight"
template = "section.html"
+++

{intro_content}
'''
        (part_path / '_index.md').write_text(index_md)

        # Convert each chapter
        for ch_weight, ch_file in enumerate(chapters, 1):
            xml_path = MANUAL_DIR / ch_file
            if not xml_path.exists():
                print(f"WARNING: {xml_path} not found", file=sys.stderr)
                continue

            title = get_chapter_title(xml_path)
            slug = slugify(ch_file)
            content = converter.convert_file(xml_path)

            # Collapse whitespace and escape TOML special characters in title
            safe_title = re.sub(r'\s+', ' ', title).strip().replace('"', '\\"')

            page_md = f'''+++
title = "{safe_title}"
weight = {ch_weight}
+++

{content}
'''
            out_path = part_path / f'{slug}.md'
            out_path.write_text(page_md)
            print(f"  Converted {ch_file} -> {part_dir}/{slug}.md")

    write_contents_page()

    print("\nConversion complete!")


if __name__ == '__main__':
    main()
