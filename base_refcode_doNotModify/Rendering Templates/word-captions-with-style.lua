
-- word-captions-field.lua
local pandoc = require 'pandoc'

function Image(elem)
  if elem.caption and #elem.caption > 0 then
    local caption_text = pandoc.utils.stringify(elem.caption)
    local openxml = '<w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:r><w:fldSimple w:instr=" SEQ Figure \* ARABIC "><w:rPr><w:noProof/></w:rPr><w:t>Figure </w:t></w:fldSimple><w:r><w:t>: ' .. caption_text .. '</w:t></w:r></w:p>'
    local new_caption = pandoc.RawBlock('openxml', openxml)
    return {elem, new_caption}
  end
end

function Table(elem)
  if elem.caption and elem.caption.long then
    local caption_text = pandoc.utils.stringify(elem.caption.long)
    local openxml = '<w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:r><w:fldSimple w:instr=" SEQ Table \* ARABIC "><w:rPr><w:noProof/></w:rPr><w:t>Table </w:t></w:fldSimple><w:r><w:t>: ' .. caption_text .. '</w:t></w:r></w:p>'
    local new_caption = pandoc.RawBlock('openxml', openxml)
    elem.caption.long = {}
    return {elem, new_caption}
  end
end
