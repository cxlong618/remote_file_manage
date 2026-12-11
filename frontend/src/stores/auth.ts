import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as apiLogin } from '@/api/auth'
import type { LoginRequest } from '@/types'

function readTokenExpiry(token: string): number {
  try {
    const encoded = token.split('.')[1]
    const payload = JSON.parse(atob(encoded.replace(/-/g, '+').replace(/_/g, '/')))
    return typeof payload.exp === 'number' ? payload.exp * 1000 : 0
  } catch {
    return 0
  }
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string>(localStorage.getItem('token') || '')
  const username = ref<string>(localStorage.getItem('username') || '')
  const loading = ref(false)

  const isAuthenticated = computed(() => !!token.value)

  // 检查 token 是否过期
  const expiresAt = computed(() => readTokenExpiry(token.value))
  const isTokenExpired = () => isAuthenticated.value && Date.now() >= expiresAt.value

  // 检查认证状态是否有效
  const isAuthValid = computed(() => {
    return isAuthenticated.value && !isTokenExpired()
  })

  // 登录
  const login = async (credentials: LoginRequest) => {
    loading.value = true
    try {
      const response = await apiLogin(credentials)
      token.value = response.access_token
      username.value = response.username

      // 持久化存储
      localStorage.setItem('token', response.access_token)
      localStorage.setItem('username', response.username)

      return true
    } catch (error) {
      return false
    } finally {
      loading.value = false
    }
  }

  // 登出
  const logout = () => {
    token.value = ''
    username.value = ''
    localStorage.removeItem('token')
    localStorage.removeItem('username')
    localStorage.removeItem('loginTime')
    // 清除重定向路径
    sessionStorage.removeItem('redirectPath')
  }

  // 清除过期认证信息
  const clearExpiredAuth = () => {
    if (isTokenExpired()) {
      logout()
      return true
    }
    return false
  }

  return {
    token,
    username,
    loading,
    isAuthenticated,
    isAuthValid,
    login,
    logout,
    clearExpiredAuth
  }
})
