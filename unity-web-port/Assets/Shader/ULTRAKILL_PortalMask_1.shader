Shader "ULTRAKILL/PortalMask" {
	Properties {
	}
    SubShader
    {
        Tags { "RenderType"="Opaque" }

        // Pass 0: Write portal occlusion bitmask into portalCompositeOcclusionData
        Pass
        {
            Cull Back
            ZClip Off
            ZTest Less
            ZWrite On
            Blend One One

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            float4 _PortalDrawBit;
            float4 _PortalClipPlane;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float3 worldPos : TEXCOORD0; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                o.worldPos = mul(unity_ObjectToWorld, v.vertex).xyz;
                return o;
            }

            float4 frag(v2f i) : SV_Target
            {
                if (dot(_PortalClipPlane.xyz, _PortalClipPlane.xyz) > 0.0001)
                {
                    clip(-(dot(i.worldPos, _PortalClipPlane.xyz) + _PortalClipPlane.w));
                }
                return _PortalDrawBit;
            }
            ENDCG
        }

        // Pass 1: Occluder mesh clears occlusion data and writes depth
        Pass
        {
            Cull Back
            ZTest Less
            ZWrite On

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                return o;
            }

            float4 frag(v2f i) : SV_Target
            {
                return float4(0.0, 0.0, 0.0, 0.0);
            }
            ENDCG
        }

        // Pass 2: Write Stencil = 1 for portal silhouette
        Pass
        {
            Cull Back
            ZClip Off
            ZTest LEqual
            Offset 0, -1
            ZWrite Off
            ColorMask 0

            Stencil
            {
                Ref 1
                Comp Always
                Pass Replace
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            float4 _PortalClipPlane;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float3 worldPos : TEXCOORD0; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                o.worldPos = mul(unity_ObjectToWorld, v.vertex).xyz;
                return o;
            }

            half4 frag(v2f i) : SV_Target
            {
                if (dot(_PortalClipPlane.xyz, _PortalClipPlane.xyz) > 0.0001)
                {
                    clip(-(dot(i.worldPos, _PortalClipPlane.xyz) + _PortalClipPlane.w));
                }
                return 0;
            }
            ENDCG
        }

        // Pass 3: Propagate nested _PortalOcclusionData bits & clear depth inside Stencil == 1 to far plane
        Pass
        {
            Cull Back
            ZClip Off
            ZTest Always
            ZWrite On
            Blend One One

            Stencil
            {
                Ref 1
                Comp Equal
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            sampler2D_float _PortalOcclusionData;
            float _InMirroredSpace;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float4 screenPos : TEXCOORD0; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.screenPos = ComputeScreenPos(o.pos);
                #if defined(UNITY_REVERSED_Z)
                    o.pos.z = 0.0;
                #else
                    o.pos.z = o.pos.w;
                #endif
                return o;
            }

            float4 frag(v2f i) : SV_Target
            {
                float2 uv = i.screenPos.xy / max(i.screenPos.w, 1e-5);
                if (_InMirroredSpace > 0.5)
                {
                    uv.x = 1.0 - uv.x;
                }
                return tex2D(_PortalOcclusionData, uv);
            }
            ENDCG
        }

        // Pass 4: Recursion portal depth stamp on portalCam (far plane inside visible silhouette)
        Pass
        {
            Cull Off
            ZClip Off
            ZTest Always
            ZWrite On
            ColorMask 0

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.5
            #include "UnityCG.cginc"

            sampler2D_float _PortalCompositeOcclusion;
            float4 _PortalDrawBit;
            float _SkipOcclusionDiscard;
            float _InMirroredSpace;
            float _PortalBitMaxValue;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float4 screenPos : TEXCOORD0; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.screenPos = ComputeScreenPos(o.pos);
                #if defined(UNITY_REVERSED_Z)
                    o.pos.z = 0.0;
                #else
                    o.pos.z = o.pos.w;
                #endif
                return o;
            }

            half4 frag(v2f i) : SV_Target
            {
                if (_SkipOcclusionDiscard < 0.5)
                {
                    float2 uv = i.screenPos.xy / max(i.screenPos.w, 1e-5);
                    if (_InMirroredSpace > 0.5)
                    {
                        uv.x = 1.0 - uv.x;
                    }
                    float bitScale = (_PortalBitMaxValue > 1.0) ? _PortalBitMaxValue : 65535.0;
                    float4 occ = tex2D(_PortalCompositeOcclusion, uv);
                    uint4 occBits = (uint4)round(saturate(occ) * bitScale);
                    uint4 reqBits = (uint4)round(saturate(_PortalDrawBit) * bitScale);
                    uint4 maskHit = occBits & reqBits;
                    if ((maskHit.x | maskHit.y | maskHit.z | maskHit.w) == 0u)
                    {
                        discard;
                    }
                }
                return 0;
            }
            ENDCG
        }

        // Pass 5: Composite portal color & outline inside Stencil == 1 (nested portal)
        Pass
        {
            Cull Back
            ZClip Off
            ZTest Always
            ZWrite On

            Stencil
            {
                Ref 1
                Comp Equal
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            sampler2D _PortalColor;
            sampler2D _PortalOutlineData;
            float _InMirroredSpace;
            float _PortalDepthLerp;
            float4 _PortalFogColor;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float4 screenPos : TEXCOORD0; };
            struct fragOut { half4 color : SV_Target0; half4 outline : SV_Target1; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.screenPos = ComputeScreenPos(o.pos);
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                return o;
            }

            fragOut frag(v2f i)
            {
                float2 uv = i.screenPos.xy / max(i.screenPos.w, 1e-5);
                if (_InMirroredSpace > 0.5)
                {
                    uv.x = 1.0 - uv.x;
                }
                fragOut o;
                half4 col = tex2D(_PortalColor, uv);
                o.color = half4(lerp(col.rgb, _PortalFogColor.rgb, _PortalDepthLerp), 1.0);
                o.outline = tex2D(_PortalOutlineData, uv);
                return o;
            }
            ENDCG
        }

        // Pass 6: Composite root portal color & outline
        Pass
        {
            Cull Back
            ZClip Off
            ZTest LEqual
            Offset 0, -1
            ZWrite Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            sampler2D _PortalColor;
            sampler2D _PortalOutlineData;
            float _InMirroredSpace;
            float _PortalDepthLerp;
            float4 _PortalFogColor;

            struct appdata { float4 vertex : POSITION; };
            struct v2f { float4 pos : SV_POSITION; float4 screenPos : TEXCOORD0; };
            struct fragOut { half4 color : SV_Target0; half4 outline : SV_Target1; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.screenPos = ComputeScreenPos(o.pos);
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                return o;
            }

            fragOut frag(v2f i)
            {
                float2 uv = i.screenPos.xy / max(i.screenPos.w, 1e-5);
                if (_InMirroredSpace > 0.5)
                {
                    uv.x = 1.0 - uv.x;
                }
                fragOut o;
                half4 col = tex2D(_PortalColor, uv);
                o.color = half4(lerp(col.rgb, _PortalFogColor.rgb, _PortalDepthLerp), 1.0);
                o.outline = tex2D(_PortalOutlineData, uv);
                return o;
            }
            ENDCG
        }
    }
}
