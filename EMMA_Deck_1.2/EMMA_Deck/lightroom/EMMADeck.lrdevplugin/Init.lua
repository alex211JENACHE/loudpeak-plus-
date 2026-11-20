-- EMMA Deck: primeste comenzi text prin socket local si le aplica in Lightroom Classic.
-- Protocol (cate o comanda pe linie):
--   inc <Param> <fractie>   mareste/micsoreaza cu fractie din intervalul parametrului
--   setn <Param> <0..1>     valoare absoluta normalizata
--   reset <Param>           valoare implicita
--   rate <0..5>   flag <pick|reject|none>   next   prev   label <red|yellow|green|blue>

local LrSocket = import 'LrSocket'
local LrTasks = import 'LrTasks'
local LrFunctionContext = import 'LrFunctionContext'
local LrDevelopController = import 'LrDevelopController'
local LrSelection = import 'LrSelection'
local LrApplicationView = import 'LrApplicationView'
local LrApplication = import 'LrApplication'
local LrLogger = import 'LrLogger'
local LrDialogs = import 'LrDialogs'
local LrPathUtils = import 'LrPathUtils'

-- jurnal simplu, scris in mai multe locuri (diagnostic)
local function note(s)
  local line = tostring(s) .. '\n'
  local dirs = {}
  pcall(function() dirs[#dirs + 1] = _PLUGIN.path end)
  pcall(function() dirs[#dirs + 1] = LrPathUtils.child(LrPathUtils.getStandardFilePath('documents'), 'LrClassicLogs') end)
  pcall(function() dirs[#dirs + 1] = LrPathUtils.getStandardFilePath('temp') end)
  for _, d in ipairs(dirs) do
    pcall(function()
      local f = io.open(LrPathUtils.child(d, 'EMMADeck_diag.txt'), 'a')
      if f then f:write(line); f:close() end
    end)
  end
end
note('Init.lua incarcat')

local PORT = 58321
local logger = LrLogger('EMMADeck')
logger:enable('logfile')   -- fisier: Documents/LrClassicLogs/EMMADeck.log

local queue = {}
logger:trace('EMMA Deck: plugin pornit, ascult pe portul ' .. PORT)

local function ensureDevelop()
  if LrApplicationView.getCurrentModuleName() ~= 'develop' then
    LrApplicationView.switchToModule('develop')
  end
end

local function clamp(v, lo, hi)
  if v < lo then return lo end
  if v > hi then return hi end
  return v
end

local labels = { red = 'toggleRedLabel', yellow = 'toggleYellowLabel',
                 green = 'toggleGreenLabel', blue = 'toggleBlueLabel' }

-- ---- crop: zoom automat la rotire (fara colturi negre) + zoom ales de utilizator ----
local cropBase, cropStrength = nil, 1.0

local function photoDims()
  local ph = LrApplication.activeCatalog():getTargetPhoto()
  if not ph then return nil end
  local d = ph:getRawMetadata('dimensions')
  if d and d.width and d.height and d.width > 0 then return d.width, d.height end
  return nil
end

local function captureCropBase()
  cropBase = nil
  pcall(function()
    local W, H = photoDims()
    if not W then return end
    local l, r = LrDevelopController.getValue('CropLeft'), LrDevelopController.getValue('CropRight')
    local t, b = LrDevelopController.getValue('CropTop'), LrDevelopController.getValue('CropBottom')
    cropBase = { W = W, H = H, l = l, r = r, t = t, b = b, ang = LrDevelopController.getValue('CropAngle') or 0 }
  end)
end

local function setRect(cx, cy, hw, hh)   -- hw/hh = jumatate de latime/inaltime, fractii din imagine
  LrDevelopController.setValue('CropLeft', clamp(cx - hw, 0, 1))
  LrDevelopController.setValue('CropRight', clamp(cx + hw, 0, 1))
  LrDevelopController.setValue('CropTop', clamp(cy - hh, 0, 1))
  LrDevelopController.setValue('CropBottom', clamp(cy + hh, 0, 1))
end

local function applyCropFit()
  if not cropBase or cropStrength <= 0 then return end
  pcall(function()
    local B = cropBase
    local th = math.rad((LrDevelopController.getValue('CropAngle') or 0) - B.ang)
    local c, sn = math.abs(math.cos(th)), math.abs(math.sin(th))
    local a0, b0 = (B.r - B.l) / 2 * B.W, (B.b - B.t) / 2 * B.H
    local k = math.min(1, (B.W / 2) / (a0 * c + b0 * sn), (B.H / 2) / (a0 * sn + b0 * c))
    k = 1 - cropStrength * (1 - k)
    setRect((B.l + B.r) / 2, (B.t + B.b) / 2, (B.r - B.l) / 2 * k, (B.b - B.t) / 2 * k)
  end)
end

local function cropZoom(x)   -- x > 0 = zoom in (strange cropul), x < 0 = zoom out
  pcall(function()
    local l, r = LrDevelopController.getValue('CropLeft'), LrDevelopController.getValue('CropRight')
    local t, b = LrDevelopController.getValue('CropTop'), LrDevelopController.getValue('CropBottom')
    local f = clamp(1 - x, 0.05, 1.5)
    setRect((l + r) / 2, (t + b) / 2, (r - l) / 2 * f, (b - t) / 2 * f)
    if cropBase then
      local B = cropBase
      local cx, cy = (B.l + B.r) / 2, (B.t + B.b) / 2
      local hw, hh = (B.r - B.l) / 2 * f, (B.b - B.t) / 2 * f
      B.l, B.r, B.t, B.b = cx - hw, cx + hw, cy - hh, cy + hh
    end
  end)
end

local function moveCrop(dir)
  pcall(function()
    local l, r = LrDevelopController.getValue('CropLeft'), LrDevelopController.getValue('CropRight')
    local t, b = LrDevelopController.getValue('CropTop'), LrDevelopController.getValue('CropBottom')
    local w, h = r - l, b - t
    local step = 0.01
    local dx = (dir == 'right' and step) or (dir == 'left' and -step) or 0
    local dy = (dir == 'down' and step) or (dir == 'up' and -step) or 0
    local nl, nt = clamp(l + dx, 0, 1 - w), clamp(t + dy, 0, 1 - h)
    if dx > 0 then
      LrDevelopController.setValue('CropRight', nl + w); LrDevelopController.setValue('CropLeft', nl)
    elseif dx < 0 then
      LrDevelopController.setValue('CropLeft', nl); LrDevelopController.setValue('CropRight', nl + w)
    end
    if dy > 0 then
      LrDevelopController.setValue('CropBottom', nt + h); LrDevelopController.setValue('CropTop', nt)
    elseif dy < 0 then
      LrDevelopController.setValue('CropTop', nt); LrDevelopController.setValue('CropBottom', nt + h)
    end
    if cropBase then
      cropBase.l, cropBase.r = cropBase.l + (nl - l), cropBase.r + (nl - l)
      cropBase.t, cropBase.b = cropBase.t + (nt - t), cropBase.b + (nt - t)
    end
  end)
end

local function handle(line)
  local cmd, a, b = line:match('^(%S+)%s*(%S*)%s*(%S*)')
  if not cmd then return end

  if cmd == 'inc' or cmd == 'setn' or cmd == 'reset' then
    ensureDevelop()
    if cmd == 'reset' then
      LrDevelopController.resetToDefault(a)
      return
    end
    if a == '__cropzoom' then cropZoom(tonumber(b) or 0); return end
    local lo, hi = LrDevelopController.getRange(a)
    if (not lo) and a == 'CropAngle' then lo, hi = -45, 45 end
    if not lo then return end
    local x = tonumber(b)
    if not x then return end
    local value
    if cmd == 'inc' then
      value = LrDevelopController.getValue(a) + (hi - lo) * x
    else
      value = lo + (hi - lo) * x
    end
    LrDevelopController.setValue(a, clamp(value, lo, hi))
    if a == 'CropAngle' then applyCropFit() end
  elseif cmd == 'tool' then
    ensureDevelop()
    LrDevelopController.selectTool(a == 'crop' and 'crop' or 'loupe')
    if a == 'crop' then LrTasks.sleep(0.15); captureCropBase() else cropBase = nil end
  elseif cmd == 'cropmove' then
    moveCrop(a)
  elseif cmd == 'cropcfg' then
    cropStrength = tonumber(a) or 1.0
  elseif cmd == 'rate' then
    LrSelection.setRating(tonumber(a) or 0)
  elseif cmd == 'flag' then
    if a == 'pick' then LrSelection.flagAsPick()
    elseif a == 'reject' then LrSelection.flagAsReject()
    else LrSelection.removeFlag() end
  elseif cmd == 'next' then
    LrSelection.nextPhoto()
  elseif cmd == 'prev' then
    LrSelection.previousPhoto()
  elseif cmd == 'label' then
    local fn = labels[a]
    if fn then LrSelection[fn]() end
  end
end

local already = false
pcall(function() already = (_PLUGIN.emmaStarted == true); _PLUGIN.emmaStarted = true end)
if already then
  note('deja pornit, ignor a doua rulare')
  LrTasks.startAsyncTask(function() pcall(LrDialogs.showBezel, 'EMMA Deck: deja pornit') end)
  return
end

LrTasks.startAsyncTask(function()
  note('task pornit')
  pcall(LrDialogs.showBezel, 'EMMA Deck: plugin activ')
  LrFunctionContext.callWithContext('EMMADeck', function(context)
    local ok, err = pcall(LrSocket.bind, {
      functionContext = context,
      address = '127.0.0.1',
      port = PORT,
      mode = 'receive',
      plugin = _PLUGIN,
      onConnecting = function(_, port) logger:trace('astept conexiune pe portul ' .. tostring(port)); note('onConnecting port ' .. tostring(port)) end,
      onConnected = function() logger:trace('client conectat'); note('client conectat'); LrDialogs.showBezel('EMMA Deck conectat') end,
      onMessage = function(_, message)
        note('mesaj: ' .. tostring(message):sub(1, 60))
        for line in tostring(message):gmatch('[^\r\n]+') do
          queue[#queue + 1] = line
        end
      end,
      onClosed = function(socket) logger:trace('client deconectat'); socket:reconnect() end,
      onError = function(socket, err)
        logger:trace('eroare socket: ' .. tostring(err)); note('eroare socket: ' .. tostring(err))
        if err == 'timeout' then socket:reconnect() end
      end,
    })
    note('bind: ' .. tostring(ok) .. ' ' .. tostring(err))
    while true do
      while #queue > 0 do
        local line = table.remove(queue, 1)
        local ok, err = pcall(handle, line)
        if not ok then logger:trace('eroare la "' .. line .. '": ' .. tostring(err)) end
      end
      LrTasks.sleep(0.01)
    end
  end)
end)
