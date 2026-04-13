-- caption-style.lua
io.stderr:write("🧪 caption-style.lua is running\n")

local pandoc = require 'pandoc'

-- Process image captions
function Image(elem)
  if elem.caption and #elem.caption > 0 then
    local caption_text = pandoc.utils.stringify(elem.caption)
    local openxml = [[
      <w:p>
        <w:pPr>
          <w:pStyle w:val="Image Caption"/>
        </w:pPr>
        <w:r>
          <w:fldSimple w:instr=" SEQ Figure \\* ARABIC ">
            <w:rPr><w:noProof/></w:rPr>
            <w:t>Figure </w:t>
          </w:fldSimple>
        </w:r>
        <w:r>
          <w:t>: ]] .. caption_text .. [[</w:t>
        </w:r>
      </w:p>
    ]]
    return {elem, pandoc.RawBlock('openxml', openxml)}
  end
end

-- Process table captions
function Table(elem)
  if elem.caption and elem.caption.long then
    local caption_text = pandoc.utils.stringify(elem.caption.long)
    local openxml = [[
      <w:p>
        <w:pPr>
          <w:pStyle w:val="Table Caption"/>
        </w:pPr>
        <w:r>
          <w:fldSimple w:instr=" SEQ Table \\* ARABIC ">
            <w:rPr><w:noProof/></w:rPr>
            <w:t>Table </w:t>
          </w:fldSimple>
        </w:r>
        <w:r>
          <w:t>: ]] .. caption_text .. [[</w:t>
        </w:r>
      </w:p>
    ]]
    -- Clear the default caption so it doesn’t duplicate
    elem.caption.long = {}
    return {elem, pandoc.RawBlock('openxml', openxml)}
  end
end
