                                                                               
  
                                                                      
                                              
  
                                                                               
                                                         
  
                                                      
  
                                                                              
                                                              
                                                                              
                                                                            
                                                                               
                                                                           
                                                                              
                                                                               
                                                                                
                                          
  
                                                                         
                                                                               
                                                   
   
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

                                                                           
                                                                           
                                                                              
                                     
const INTERFACE_PORT = 5273
const LIBRARY_PORT = 8421

                                       
  
                                                                               
                                                                           
                                                                              
                                                                              
                                                                              
                                                                        
                                                                               
                                                                                  
                           
const LIBRARY_API =
  `http://127.0.0.1:${Number(process.env['CASTDEN_LIBRARY_PORT']) || LIBRARY_PORT}`

export default defineConfig({
  plugins: [react()],
  server: {
    port: INTERFACE_PORT,
                                                                           
                                                                           
                                                            
    strictPort: true,
    proxy: {
      '/docs': {
        target: LIBRARY_API,
        changeOrigin: false,
      },
      '/api': {
        target: LIBRARY_API,
        changeOrigin: false,
      },
                                                                              
                                                                             
                                                                             
                        
      '/media': {
        target: LIBRARY_API,
        changeOrigin: false,
      },
    },
  },
})
