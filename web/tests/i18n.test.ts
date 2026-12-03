                                                                                
  
               
  
                                                                        
                                                                               
                                                                               
                                                                             
                                            
   
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

import { installCore, installedKeys, t } from '../src/i18n.ts'

beforeEach(() => {
  installCore({})
})

test('a key nobody defined renders as itself, visibly', () => {
                                                                         
                                                                             
  assert.equal(t('setup.checks'), 'setup.checks')
})

test('a defined key renders its text', () => {
  installCore({ 'setup.checks': 'CHECKS' })
  assert.equal(t('setup.checks'), 'CHECKS')
})

test('a key translated to an empty string counts as missing', () => {
                                                                             
                                                                      
  installCore({ 'setup.checks': '' })
  assert.equal(t('setup.checks'), 'setup.checks')
})

test('installing a second language replaces the first rather than merging', () => {
                                                                             
                                                                               
                                    
  installCore({ 'setup.checks': 'CHECKS', 'setup.reset': 'RESET' })
  installCore({ 'setup.checks': 'VERIFICATIONS' })
  assert.equal(t('setup.checks'), 'VERIFICATIONS')
  assert.equal(t('setup.reset'), 'setup.reset')
})

test('the table cannot be mutated through the object that was handed in', () => {
                                                                           
                                                                         
                                                
  const table = { 'setup.checks': 'CHECKS' }
  installCore(table)
  table['setup.checks'] = 'TAMPERED'
  assert.equal(t('setup.checks'), 'CHECKS')
})

test('a key that collides with a built-in property is still just a key', () => {
                                                                           
                                                                               
                                                                             
                                                                           
  installCore({})
  assert.equal(t('constructor'), 'constructor')
  assert.equal(t('toString'), 'toString')
})

test('the installed keys are reported for a diagnostic, sorted', () => {
  installCore({ b: '2', a: '1' })
  assert.deepEqual(installedKeys(), ['a', 'b'])
})
