import api from './index'
import type { FileListResponse, FileInfo } from '@/types'

export const getFileList = async (path: string = '', signal?: AbortSignal): Promise<FileListResponse> => {
  const response = await api.get<FileListResponse>('/files/list', {
    params: { path },
    signal
  })
  return response.data
}

export const getFileInfo = async (path: string, currentPath?: string): Promise<FileInfo> => {
  const response = await api.get<FileInfo>('/files/info', {
    params: { path, current_path: currentPath }
  })
  return response.data
}

export const deleteFile = async (path: string): Promise<{ success: boolean; message: string }> => {
  const response = await api.delete('/files/', {
    params: { path }
  })
  return response.data
}

/**
 * 批量删除文件
 */
export const batchDeleteFiles = async (paths: string[]): Promise<{ success: boolean; deleted: number; failed: number; errors: string[] }> => {
  const response = await api.post('/files/batch-delete', { paths })
  return response.data
}

/**
 * 批量移动文件
 */
export const batchMoveFiles = async (paths: string[], targetPath: string, overwrite: boolean = false): Promise<{ success: boolean; moved: number; failed: number; errors: string[] }> => {
  const response = await api.post('/files/batch-move', {
    paths,
    target_path: targetPath,
    overwrite
  })
  return response.data
}

/**
 * 批量下载文件（ZIP）
 */
export const batchDownloadFiles = async (paths: string[], zipName: string = 'download.zip') => {
  const response = await api.post('/files/batch-download', { paths }, {
    responseType: 'blob'
  })

  const url = window.URL.createObjectURL(new Blob([response.data]))
  const link = document.createElement('a')
  link.href = url
  link.download = zipName
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

export const previewText = async (path: string, signal?: AbortSignal): Promise<{ content: string }> => {
  const response = await api.get<{ content: string }>('/files/preview/text', {
    params: { path },
    signal
  })
  return response.data
}

export const getMediaUrl = (path: string): string => {
  return `/api/files/preview/stream?path=${encodeURIComponent(path)}`
}

export const getDownloadUrl = (path: string): string => {
  return `/api/files/download?path=${encodeURIComponent(path)}`
}

/**
 * 下载文件（使用 axios，携带认证 token）
 */
export const downloadFile = async (path: string, fileName: string) => {
  const response = await api.get('/files/download', {
    params: { path },
    responseType: 'blob' // 接收二进制数据
  })

  // 创建下载链接
  const url = window.URL.createObjectURL(new Blob([response.data]))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url) // 释放内存
}

/**
 * 下载文件夹（ZIP 压缩）
 */
export const downloadFolder = async (path: string, fileName: string) => {
  const response = await api.get('/files/download-folder', {
    params: { path },
    responseType: 'blob'
  })

  const url = window.URL.createObjectURL(new Blob([response.data]))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

/**
 * 获取媒体文件的 Blob URL（带认证，用于图片、视频、音频预览）
 */
export const getMediaBlobUrl = async (path: string, signal?: AbortSignal): Promise<string> => {
  const response = await api.get('/files/preview/stream', {
    params: { path },
    signal,
    responseType: 'blob'
  })
  return window.URL.createObjectURL(response.data)
}
