/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  /** 拥有评审资料包/签收面板的模块。 */
  delivery?: 'review' | 'conclusion'
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type ManifestEntry = {
  签号: string
  稿件: string
  意见id: number
  评审编号: string
  正文: string
  落款: string
  编号核对: string
  修订来源?: string
  有效?: boolean
}

export type PacketSummary = {
  id: number
  packet_no: string
  submission: string
  manuscript: string
  version: number
  status: string
  opinion_count: number
  sign_numbers: string[]
  manifest_count: number
  receipt_no: string
  receipt_status: string
  downloads: { 签号: string; 页: string; 时间: string }[]
  revision_source: { 意见id: number; 修订来源: string }[]
  created_at: string
}

export type PacketManifest = {
  packet_no: string
  submission: string
  manuscript: string
  version: number
  status: string
  created_at: string
  entries: ManifestEntry[]
  checked: { 正文: number; 落款: number; 编号: number }
  revision_source: { 意见id: number; 修订来源: string }[]
  downloads: { 签号: string; 页: string; 时间: string }[]
  file: string
  filename: string
}

export type ReceiptEntry = {
  签号: string
  稿件: string
  意见id: number
  评审编号: string
  正文: string
  落款: string
  编号核对: string
  正文内容: string
  落款内容: string
  修订来源: string
  收到正文: boolean
  收到落款: boolean
  收到编号: boolean
  正文可接收: boolean
  落款可接收: boolean
}

export type Receipt = {
  id: number
  receipt_no: string
  packet_id: number
  packet_no: string
  packet_version: number
  submission: string
  manuscript: string
  status: string
  action: string
  created_at: string
  updated_at: string
  entries: ReceiptEntry[]
  欠正文: string[]
  欠落款: string[]
  欠编号: string[]
  原稿处置: string
  补件状态: string
  remark: string
  revision_source: { 意见id: number; 修订来源: string }[]
  digest: string
  conclusion_id?: number
}

export type PendingConclusion = {
  id: number
  结论编号: string
  关联方案: string
  结论摘要: string
  负责人: string
  status: string
  送审批次: string
  资料包: string
  资料包id: number
  资料包状态: string
  资料包版本: number | string
  回执: string
  回执id: number
  资料签收: string
  欠正文: string
  原稿处置: string
  补件状态: string
  资料校验码: string
  可审核: boolean
  不可审核原因: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
