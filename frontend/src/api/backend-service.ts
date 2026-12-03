import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult, EntryRow, OverviewResult, PageResult, PacketManifest, PacketSummary,
  PendingConclusion, Receipt,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  remark?: string,
  received?: { 签号: string; 正文?: boolean; 落款?: boolean; 编号?: boolean }[],
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, remark: remark ?? null, received: received ?? [] }),
  })
  return await response.json()
}

export async function listPackets(submission?: string): Promise<PacketSummary[]> {
  const query = submission ? `?${new URLSearchParams({ submission })}` : ''
  const response = await request(`/api/review-packet${query}`)
  if (!response.ok) throw new Error('资料包列表读取失败')
  return (await response.json()).items as PacketSummary[]
}

export async function createPacket(
  submission: string,
  manuscript: string,
  opinionIds: number[],
): Promise<ActionResult> {
  const response = await request('/api/review-packet', {
    method: 'POST',
    body: JSON.stringify({ submission, manuscript, opinion_ids: opinionIds }),
  })
  return await response.json()
}

export async function getPacket(packetId: number): Promise<PacketManifest> {
  const response = await request(`/api/review-packet/${packetId}`)
  if (!response.ok) throw new Error('资料包目录读取失败')
  return await response.json()
}

export async function runPacketAction(
  packetId: number,
  action: string,
  remark?: string,
): Promise<ActionResult> {
  const response = await request(`/api/review-packet/${packetId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, remark: remark ?? null }),
  })
  return await response.json()
}

function filenameFrom(response: Response, fallback: string): string {
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (encoded) return decodeURIComponent(encoded[1])
  const plain = disposition.match(/filename="([^"]+)"/i)
  return plain?.[1] ?? fallback
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function downloadDelivery(
  packetId: number,
  signNo: string | null,
  page: string,
): Promise<void> {
  const params = new URLSearchParams({ page })
  if (signNo) params.set('sign_no', signNo)
  const response = await request(`/api/review-packet/${packetId}/download?${params}`)
  if (!response.ok) throw new Error('交付文件下载失败')
  const body = await response.text()
  saveBlob(new Blob([body], { type: 'text/csv;charset=utf-8' }), filenameFrom(response, '交付文件.csv'))
}

export async function signPacket(
  packetId: number,
  received: { 签号: string; 正文?: boolean; 落款?: boolean; 编号?: boolean }[],
  action: '签收' | '退件' = '签收',
  remark?: string,
): Promise<ActionResult> {
  const response = await request(`/api/review-receipt/packets/${packetId}`, {
    method: 'POST',
    body: JSON.stringify({ action, received, remark: remark ?? null }),
  })
  return await response.json()
}

export async function listReceipts(submission?: string): Promise<Receipt[]> {
  const query = submission ? `?${new URLSearchParams({ submission })}` : ''
  const response = await request(`/api/review-receipt${query}`)
  if (!response.ok) throw new Error('签收回执读取失败')
  return (await response.json()).items as Receipt[]
}

export async function getReceipt(receiptId: number): Promise<Receipt> {
  const response = await request(`/api/review-receipt/${receiptId}`)
  if (!response.ok) throw new Error('签收回执读取失败')
  return await response.json()
}

export async function runReceiptAction(
  receiptId: number,
  action: '补件' | '退件',
  received: { 签号: string; 正文?: boolean; 落款?: boolean; 编号?: boolean }[] = [],
  remark?: string,
): Promise<ActionResult> {
  const response = await request(`/api/review-receipt/${receiptId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, received, remark: remark ?? null }),
  })
  return await response.json()
}

export async function downloadReceipt(receiptId: number): Promise<void> {
  const response = await request(`/api/review-receipt/${receiptId}/download`)
  if (!response.ok) throw new Error('封存资料下载失败')
  const body = await response.text()
  saveBlob(new Blob([body], { type: 'text/csv;charset=utf-8' }), filenameFrom(response, '封存资料.csv'))
}

export async function loadPendingConclusions(): Promise<PendingConclusion[]> {
  const response = await request('/api/conclusion/pending-conclusions')
  if (!response.ok) throw new Error('待审清单读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
